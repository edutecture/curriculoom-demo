from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from datetime import datetime, timezone
from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from typing import Any, Optional
from urllib.parse import quote, unquote, urlsplit

from app import __version__, config, extensions
from app.store import archive
from app.store.archive import Dump
from app.web.application import app, templates


async def _unreadable_snapshot_handler(request: Request, exc: Exception):
    unsupported = isinstance(exc, archive.UnsupportedVocabulary)
    status = 422 if unsupported else 409
    if request.url.path.startswith("/api/"):
        return JSONResponse({"ok": False, "error": {"status": status, "message": str(exc)}},
                            status_code=status)
    return _render(request, "error.html", what="", message=str(exc),
                   heading="Unsupported snapshot format" if unsupported
                   else "Snapshot still being written",
                   status_code=status)


app.add_exception_handler(archive.UnsupportedVocabulary, _unreadable_snapshot_handler)
app.add_exception_handler(archive.DumpInProgress, _unreadable_snapshot_handler)

def _fmt_ts(value: Any) -> str:
    if not value:
        return "—"
    try:
        dt = datetime.fromisoformat(str(value))
        return dt.strftime("%d %b %Y %H:%M UTC")
    except ValueError:
        return str(value)


def _fmt_epoch(value: Any) -> str:
    try:
        return datetime.fromtimestamp(int(value), tz=timezone.utc).strftime("%d %b %Y")
    except (TypeError, ValueError, OSError):
        return "—"


_EVENT_TONE = {
    "validated": "accent", "index_rebuilt": "na",
}

_DUMP_STATUS_TONE = {
    "complete": "pass",
}


def _extra_tones(table: str) -> dict:
    return extensions.display_tones().get(table) or {}


templates.env.filters["ts"] = _fmt_ts
templates.env.filters["epoch"] = _fmt_epoch
templates.env.filters["event_tone"] = lambda e: (
    _EVENT_TONE.get(e) or _extra_tones("event").get(e, "na"))
templates.env.filters["dump_tone"] = lambda s: (
    _DUMP_STATUS_TONE.get(s) or _extra_tones("status").get(s, "na"))
templates.env.filters["compact_json"] = lambda v: json.dumps(v, ensure_ascii=False)
templates.env.filters["pathseg"] = lambda v: quote(str(v), safe="")

def _latest_dump() -> Optional[Dump]:
    usable = [d for d in archive.list_dumps()
              if (d.path / "model.json").is_file() and d.supported()]
    if not usable:
        return None
    for d in usable:
        try:
            if str(d.manifest().get("status") or "").startswith("complete"):
                return d
        except archive.DumpInProgress:
            continue
    return usable[0]


def _programmes_overview() -> list[dict]:
    by_prog: dict[str, dict] = {}
    order: list[str] = []
    for dump in archive.list_dumps():
        m = dump.manifest()
        prog = (m.get("programme") or {}).get("name") or "—"
        if prog not in by_prog:
            by_prog[prog] = {
                "programme": prog, "latest": dump.dump_id,
                "when": m.get("finished_at") or m.get("started_at"),
                "status": m.get("status") or "?", "count": 0,
            }
            order.append(prog)
        by_prog[prog]["count"] += 1
    return [by_prog[p] for p in order]


def _rebuild_index() -> str:
    try:
        from app.store.index import rebuild
        rebuild()
        return "Index rebuilt."
    except Exception as e:  # noqa: BLE001 — includes ImportError by design
        return f"Index rebuild skipped: {e}"


_FLASH_KEY = secrets.token_bytes(32)
_FLASH_TTL_SECONDS = 60


def _flash_signature(msg: str, path: str, issued: str) -> str:
    data = "\n".join((path, issued, msg)).encode("utf-8")
    return hmac.new(_FLASH_KEY, data, hashlib.sha256).hexdigest()[:32]


def _flash_message(request: Request) -> str:
    msg = request.query_params.get("msg", "")
    sig = request.query_params.get("sig", "")
    issued = request.query_params.get("t", "")
    if not (msg and sig and issued.isascii() and issued.isdigit()
            and len(issued) <= 12):
        return ""
    age = time.time() - int(issued)
    if not -5 <= age <= _FLASH_TTL_SECONDS:
        return ""
    expected = _flash_signature(msg, request.scope.get("path") or "", issued)
    if hmac.compare_digest(sig.encode("utf-8"), expected.encode("ascii")):
        return msg
    return ""


def _render(request: Request, template: str, **ctx) -> HTMLResponse:
    latest = _latest_dump()
    base = {
        "request": request,
        "version": __version__,
        "nav_path": request.url.path,
        "latest_dump_id": latest.dump_id if latest else None,
        "msg": _flash_message(request),
        "source_mode": config.SOURCE_MODE,
    }
    base.update(ctx)
    status = ctx.get("status_code", 200)
    return templates.TemplateResponse(request, template, base, status_code=status)


def _not_found(request: Request, what: str) -> HTMLResponse:
    return _render(request, "error.html", what=what, status_code=404)


def _redirect(url: str, msg: str = "") -> RedirectResponse:
    if msg:
        issued = str(int(time.time()))
        path = unquote(urlsplit(url).path)
        url += (("&" if "?" in url else "?") + "msg=" + quote(msg)
                + "&t=" + issued
                + "&sig=" + _flash_signature(msg, path, issued))
    return RedirectResponse(url, status_code=303)

def _safe_local_path(value: str) -> bool:
    if not value or not value.startswith("/") or value.startswith("//"):
        return False
    if "\\" in value or any(ord(c) < 32 or ord(c) == 127 for c in value):
        return False
    return "://" not in value.split("?", 1)[0]


def _truthy(value: str) -> bool:
    return str(value).lower() in ("1", "true", "on", "yes")


def _bad_request(request: Request, message: str) -> HTMLResponse:
    return _render(request, "error.html", what="", message=message,
                   heading="Bad request", status_code=400)


def _audit_events(limit: int) -> list[dict]:
    out = []
    for e in archive.read_audit(limit=limit):
        if e.get("event") == "rule_crashed":
            d = e.get("detail") or {}
            e = {**e, "detail": {
                "rule_id": d.get("rule_id"),
                "error_type": str(d.get("error", "")).split(":", 1)[0]}}
        out.append(e)
    return out


