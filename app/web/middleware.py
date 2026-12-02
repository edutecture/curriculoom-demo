from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse, PlainTextResponse
from urllib.parse import urlsplit

from app import auth, config
from app.web.application import _log, app


_UI_AUTH_EXEMPT_EXACT = frozenset({"/healthz"})
_UI_AUTH_EXEMPT_PREFIXES = ("/api/v1/", "/static/")


_API_PREFIX = "/api/v1"


def _refusal(path: str, status: int, message: str):
    if path == _API_PREFIX or path.startswith(_API_PREFIX + "/"):
        return JSONResponse(
            {"ok": False, "error": {"status": status, "message": message}},
            status_code=status)
    return PlainTextResponse(message, status_code=status)


@app.middleware("http")
async def _ui_auth(request: Request, call_next):
    path = request.url.path
    exempt = (path in _UI_AUTH_EXEMPT_EXACT
              or path.startswith(_UI_AUTH_EXEMPT_PREFIXES))
    if not exempt:
        backend = auth.resolve_backend()
        identity = backend.identify(request)
        if identity is None:
            return backend.challenge(request)
        request.state.identity = identity
    return await call_next(request)


@app.middleware("http")
async def _same_origin_guard(request: Request, call_next):
    if request.method == "POST":
        origin = request.headers.get("origin")
        if origin:
            if origin.strip() == "null":
                same = (request.headers.get("sec-fetch-site") or "") == "same-origin"
            else:
                try:
                    parts = urlsplit(origin)
                except ValueError:
                    parts = None
                same = parts is not None and (
                    _without_default_port(parts.netloc, parts.scheme)
                    == _without_default_port(request.headers.get("host") or "",
                                             parts.scheme))
            if not same:
                return _refusal(request.url.path, 403,
                                "Cross-origin POST rejected.")
    return await call_next(request)

_DEFAULT_PORTS = {"http": "80", "https": "443"}


def _without_default_port(netloc: str, scheme: str) -> str:
    netloc = (netloc or "").strip().lower()
    port = _DEFAULT_PORTS.get((scheme or "").lower())
    if port and netloc.endswith(":" + port):
        return netloc[:-len(port) - 1]
    return netloc


def _host_allowed(host_header: str) -> bool:
    allowed = config.ALLOWED_HOSTS
    if "*" in allowed:
        return True
    host = (host_header or "").strip().lower()
    name = host
    if ":" in host and not host.endswith("]"):
        name, port = host.rsplit(":", 1)
        if not (port.isascii() and port.isdigit()):
            return False
    return host in allowed or name in allowed


@app.middleware("http")
async def _trusted_host(request: Request, call_next):
    if (request.scope.get("path") != "/healthz"
            and not _host_allowed(request.headers.get("host") or "")):
        return _refusal(request.url.path, 400, "Invalid host header.")
    return await call_next(request)

_BODY_TOO_LARGE = "Request body too large."
_BODYLESS_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


class _BodyLimitMiddleware:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        limit = config.MAX_BODY_BYTES
        if (scope["type"] != "http" or limit <= 0
                or scope["method"] in _BODYLESS_METHODS):
            await self.app(scope, receive, send)
            return
        refusal = _refusal(scope.get("path") or "", 413, _BODY_TOO_LARGE)
        for name, value in scope["headers"]:
            if name == b"content-length":
                try:
                    announced = int(value)
                except ValueError:
                    announced = 0
                if announced > limit:
                    await refusal(scope, receive, send)
                    return
                break
        seen = 0
        exceeded = False
        started = False

        async def counted_receive():
            nonlocal seen, exceeded
            if exceeded:
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > limit:
                    exceeded = True
                    return {"type": "http.disconnect"}
            return message

        async def guarded_send(message) -> None:
            nonlocal started
            if exceeded and not started:
                return
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, counted_receive, guarded_send)
        except Exception:
            if not (exceeded and not started):
                raise
        if exceeded and not started:
            await refusal(scope, receive, send)


app.add_middleware(_BodyLimitMiddleware)

_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
}

_CSP_DIRECTIVES = (
    "default-src 'none'",
    "script-src 'self'",
    "style-src 'self'",
    "img-src 'self'",
    "font-src 'self'",
    "connect-src 'self'",
    "form-action 'self'",
    "base-uri 'none'",
    "frame-ancestors 'none'",
)

_CSP_DEBUG_RELAXATIONS = {
    "connect-src 'self'": "connect-src 'self' ws: wss:",
    "script-src 'self'": "script-src 'self' 'unsafe-inline'",
}


def content_security_policy() -> str:
    directives = _CSP_DIRECTIVES
    if config.DEBUG:
        directives = tuple(_CSP_DEBUG_RELAXATIONS.get(d, d) for d in directives)
    return "; ".join(directives)


@app.middleware("http")
async def _security_headers(request: Request, call_next):
    try:
        response = await call_next(request)
    except Exception:  # noqa: BLE001 - an unhandled error is still a response
        _log.exception("unhandled error on %s %s", request.method, request.url.path)
        response = _refusal(request.url.path, 500, "Internal Server Error")
    for name, value in _SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    response.headers.setdefault("Content-Security-Policy",
                                content_security_policy())
    path = request.url.path
    if path != "/healthz" and not path.startswith("/static/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response

