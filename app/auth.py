from __future__ import annotations

import base64
import hmac
from dataclasses import dataclass
from typing import Optional, Protocol, runtime_checkable

from fastapi import Request
from fastapi.responses import PlainTextResponse, Response

from app import config


class AuthConfigError(RuntimeError): ...


@dataclass(frozen=True)
class Identity:
    subject: str
    display: str
    method: str


UNKNOWN_IDENTITY = Identity(subject="", display="", method="")


@runtime_checkable
class AuthBackend(Protocol):
    method: str

    def identify(self, request: Request) -> Optional[Identity]:
        ...

    def challenge(self, request: Request) -> Response:
        ...


class OpenBackend:
    method = "open"
    _IDENTITY = Identity(subject="local", display="local", method="open")

    def identify(self, request: Request) -> Optional[Identity]:
        return self._IDENTITY

    def challenge(self, request: Request) -> Response:
        raise AssertionError("OpenBackend never challenges")


class BasicBackend:
    method = "basic"

    def identify(self, request: Request) -> Optional[Identity]:
        header = request.headers.get("authorization", "")
        scheme, _, encoded = header.partition(" ")
        if scheme.lower() != "basic" or not encoded:
            return None
        try:
            user, _, password = base64.b64decode(encoded).decode("utf-8").partition(":")
        except (ValueError, UnicodeDecodeError):
            return None
        expected_user = config.UI_USER or "reviewer"
        user_ok = hmac.compare_digest(user.encode(), expected_user.encode())
        pass_ok = hmac.compare_digest(password.encode(),
                                      (config.UI_PASSWORD or "").encode())
        if not (user_ok and pass_ok):
            return None
        return Identity(subject=expected_user, display=expected_user,
                        method=self.method)

    def challenge(self, request: Request) -> Response:
        return PlainTextResponse(
            "Authentication required.", status_code=401,
            headers={"WWW-Authenticate": 'Basic realm="curriculoom"'})


BACKENDS: dict[str, type] = {"open": OpenBackend, "basic": BasicBackend}


def _mode() -> str:
    explicit = (config.AUTH_MODE or "").strip().lower()
    if explicit:
        return explicit
    return "basic" if config.UI_PASSWORD else "open"


def ui_is_open() -> bool:
    return _mode() == "open"


def resolve_backend() -> AuthBackend:
    name = _mode()
    factory = BACKENDS.get(name)
    if factory is None:
        raise AuthConfigError(
            f"CURRICULOOM_AUTH={name!r} is not a known auth mode. "
            f"Known modes: {', '.join(sorted(BACKENDS))}. Refusing to start: a "
            "typo here must never silently leave the UI open.")
    return factory()


def validate_auth_mode() -> None:
    backend = resolve_backend()
    if isinstance(backend, BasicBackend) and not config.UI_PASSWORD:
        raise AuthConfigError(
            "CURRICULOOM_AUTH=basic requires CURRICULOOM_UI_PASSWORD to be "
            "set (it is currently empty). Set CURRICULOOM_UI_PASSWORD, or "
            "unset CURRICULOOM_AUTH to fall back to the open UI. Refusing to "
            "start: a blank password must never authenticate.")


def identity_of(request: Request) -> Identity:
    return getattr(request.state, "identity", UNKNOWN_IDENTITY)
