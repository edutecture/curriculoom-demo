from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app

EXPECTED = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "same-origin",
}


@pytest.fixture
def client(tmp_data, monkeypatch):
    monkeypatch.setattr(config, "AUTH_MODE", "")
    monkeypatch.setattr(config, "UI_PASSWORD", "")
    monkeypatch.setattr(config, "DEBUG", False)
    return TestClient(app)


@pytest.mark.parametrize("path", ["/", "/dumps", "/healthz",
                                 "/static/app.css", "/api/v1/dumps"])
def test_headers_on_every_surface(client, path):
    r = client.get(path)
    for name, value in EXPECTED.items():
        assert r.headers.get(name) == value, f"{path} missing {name}"
    assert "content-security-policy" in r.headers, path


def test_headers_on_the_401(tmp_data, monkeypatch):
    monkeypatch.setattr(config, "AUTH_MODE", "basic")
    monkeypatch.setattr(config, "UI_USER", "reviewer")
    monkeypatch.setattr(config, "UI_PASSWORD", "hunter2-secret")
    monkeypatch.setattr(config, "DEBUG", False)
    r = TestClient(app).get("/")
    assert r.status_code == 401
    for name, value in EXPECTED.items():
        assert r.headers.get(name) == value
    assert "content-security-policy" in r.headers


def test_the_policy_is_exactly_the_agreed_one(client):
    csp = client.get("/").headers["content-security-policy"]
    directives = {d.split(" ", 1)[0]: d for d in csp.split("; ")}
    assert directives["default-src"] == "default-src 'none'"
    assert directives["script-src"] == "script-src 'self'"
    assert directives["style-src"] == "style-src 'self'"
    assert directives["img-src"] == "img-src 'self'"
    assert directives["font-src"] == "font-src 'self'"
    assert directives["connect-src"] == "connect-src 'self'"
    assert directives["form-action"] == "form-action 'self'"
    assert directives["base-uri"] == "base-uri 'none'"
    assert directives["frame-ancestors"] == "frame-ancestors 'none'"


def test_no_unsafe_directives(client):
    csp = client.get("/").headers["content-security-policy"]
    assert "unsafe-inline" not in csp
    assert "unsafe-eval" not in csp


def test_no_hsts_from_the_app(client):
    assert "strict-transport-security" not in client.get("/").headers


def test_debug_relaxes_exactly_two_directives(tmp_data, monkeypatch):
    monkeypatch.setattr(config, "AUTH_MODE", "")
    monkeypatch.setattr(config, "UI_PASSWORD", "")
    monkeypatch.setattr(config, "DEBUG", True)
    csp = TestClient(app).get("/").headers["content-security-policy"]
    directives = {d.split(" ", 1)[0]: d for d in csp.split("; ")}
    assert directives["connect-src"] == "connect-src 'self' ws: wss:"
    assert directives["script-src"] == "script-src 'self' 'unsafe-inline'"
    assert directives["style-src"] == "style-src 'self'"
    assert directives["default-src"] == "default-src 'none'"
    assert "unsafe-eval" not in csp


def test_without_debug_nothing_of_the_dev_reloader_reaches_a_response(client):
    from app.web.application import _hot_reload

    assert not config.DEBUG, (
        "CURRICULOOM_DEBUG is set in this test environment; the assertions "
        "below describe the shipped configuration and cannot be trusted here.")
    assert _hot_reload is None, (
        "app.main._hot_reload is wired at import time — it must be None "
        "whenever CURRICULOOM_DEBUG is unset.")

    r = client.get("/")
    csp = r.headers["content-security-policy"]
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp
    assert "connect-src 'self'" in csp
    assert " ws:" not in csp and " wss:" not in csp

    body = r.text
    assert "<script>" not in body, (
        "the production page carries an inline <script>; script-src 'self' "
        "blocks it, and permitting it would need the DEBUG relaxation.")
    assert body.count("<script") == body.count("<script src=")
    assert "/hot-reload" not in body

    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/hot-reload"):
            pass


def test_a_route_can_still_override_deliberately(client, monkeypatch):
    from fastapi import FastAPI
    from fastapi.responses import PlainTextResponse

    from app.web.middleware import _security_headers

    probe_app = FastAPI()
    probe_app.middleware("http")(_security_headers)

    @probe_app.get("/__csp_override_probe")
    def probe():
        return PlainTextResponse(
            "ok", headers={"X-Frame-Options": "SAMEORIGIN"})

    r = TestClient(probe_app).get("/__csp_override_probe")
    assert r.headers["x-frame-options"] == "SAMEORIGIN"


def test_headers_on_an_unhandled_error(tmp_data, monkeypatch):
    from app.store import archive

    def boom(*_a, **_kw):
        raise RuntimeError("secret-internal-detail")

    monkeypatch.setattr(config, "DEBUG", False)
    monkeypatch.setattr(archive, "list_dumps", boom)
    r = TestClient(app, raise_server_exceptions=False).get("/dumps")
    assert r.status_code == 500
    assert "secret-internal-detail" not in r.text and "Traceback" not in r.text
    for name, value in EXPECTED.items():
        assert r.headers.get(name) == value
    assert "content-security-policy" in r.headers

