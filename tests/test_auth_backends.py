from __future__ import annotations

import base64

import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from app import auth, config

USER = "reviewer"
PASSWORD = "hunter2-secret"


def _request(headers: dict[str, str] | None = None) -> Request:
    raw = [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    return Request({"type": "http", "method": "GET", "path": "/",
                    "headers": raw, "query_string": b""})


def _basic(user: str, password: str) -> dict[str, str]:
    token = base64.b64encode(f"{user}:{password}".encode()).decode()
    return {"authorization": f"Basic {token}"}


def test_open_backend_always_identifies():
    identity = auth.OpenBackend().identify(_request())
    assert identity == auth.Identity(subject="local", display="local",
                                     method="open")


def test_open_backend_never_challenges():
    with pytest.raises(AssertionError):
        auth.OpenBackend().challenge(_request())


@pytest.fixture
def basic(monkeypatch):
    monkeypatch.setattr(config, "UI_USER", USER)
    monkeypatch.setattr(config, "UI_PASSWORD", PASSWORD)
    return auth.BasicBackend()


def test_basic_backend_accepts_correct_credentials(basic):
    identity = basic.identify(_request(_basic(USER, PASSWORD)))
    assert identity is not None
    assert identity.subject == USER
    assert identity.method == "basic"


@pytest.mark.parametrize("user,password", [
    (USER, "wrong-password"),
    ("wronguser", PASSWORD),
    ("wronguser", "wrong-password"),
])
def test_basic_backend_rejects_wrong_credentials(basic, user, password):
    assert basic.identify(_request(_basic(user, password))) is None


@pytest.mark.parametrize("header", [
    "",
    "Bearer abc",
    "Basic",
    "Basic !!!not-base64!!!",
])
def test_basic_backend_rejects_malformed_headers(basic, header):
    assert basic.identify(_request({"authorization": header} if header else {})) is None


def test_basic_backend_compares_both_halves_without_early_out(basic, monkeypatch):
    calls = []
    real = auth.hmac.compare_digest

    def counting(a, b):
        calls.append((a, b))
        return real(a, b)

    monkeypatch.setattr(auth.hmac, "compare_digest", counting)
    assert basic.identify(_request(_basic("wronguser", "wrong-password"))) is None
    assert len(calls) == 2


def test_basic_backend_challenge_is_todays_401(basic):
    response = basic.challenge(_request())
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == 'Basic realm="curriculoom"'


def test_default_is_open_when_no_password(monkeypatch):
    monkeypatch.setattr(config, "AUTH_MODE", "")
    monkeypatch.setattr(config, "UI_PASSWORD", "")
    assert isinstance(auth.resolve_backend(), auth.OpenBackend)


def test_default_is_basic_when_password_set(monkeypatch):
    monkeypatch.setattr(config, "AUTH_MODE", "")
    monkeypatch.setattr(config, "UI_PASSWORD", PASSWORD)
    assert isinstance(auth.resolve_backend(), auth.BasicBackend)


def test_explicit_mode_wins_over_the_default(monkeypatch):
    monkeypatch.setattr(config, "AUTH_MODE", "open")
    monkeypatch.setattr(config, "UI_PASSWORD", PASSWORD)
    assert isinstance(auth.resolve_backend(), auth.OpenBackend)


def test_unknown_mode_raises(monkeypatch):
    monkeypatch.setattr(config, "AUTH_MODE", "bogus")
    with pytest.raises(auth.AuthConfigError):
        auth.resolve_backend()
    with pytest.raises(auth.AuthConfigError):
        auth.validate_auth_mode()


def test_basic_with_empty_password_refuses_to_boot(monkeypatch):
    monkeypatch.setattr(config, "AUTH_MODE", "basic")
    monkeypatch.setattr(config, "UI_PASSWORD", "")
    with pytest.raises(auth.AuthConfigError) as exc:
        auth.validate_auth_mode()
    assert "CURRICULOOM_UI_PASSWORD" in str(exc.value)


def test_basic_with_password_boots(monkeypatch):
    monkeypatch.setattr(config, "AUTH_MODE", "basic")
    monkeypatch.setattr(config, "UI_PASSWORD", PASSWORD)
    auth.validate_auth_mode()


def test_empty_mode_and_empty_password_still_boots_open(monkeypatch):
    monkeypatch.setattr(config, "AUTH_MODE", "")
    monkeypatch.setattr(config, "UI_PASSWORD", "")
    auth.validate_auth_mode()
    assert isinstance(auth.resolve_backend(), auth.OpenBackend)


def test_unknown_mode_refuses_to_start(tmp_data, monkeypatch):
    monkeypatch.setattr(config, "AUTH_MODE", "bogus")
    from app.main import app
    with pytest.raises(auth.AuthConfigError):
        with TestClient(app):
            pass


def test_identity_is_attached_to_gated_requests(tmp_data, monkeypatch):
    monkeypatch.setattr(config, "AUTH_MODE", "")
    monkeypatch.setattr(config, "UI_PASSWORD", "")
    from app.main import app

    seen = {}

    @app.get("/__identity_probe")
    def probe(request: Request):
        identity = auth.identity_of(request)
        seen["subject"] = identity.subject
        seen["method"] = identity.method
        return {"ok": True}

    client = TestClient(app)
    assert client.get("/__identity_probe").status_code == 200
    assert seen == {"subject": "local", "method": "open"}


def test_identity_of_never_raises_without_middleware():
    assert auth.identity_of(_request()) is auth.UNKNOWN_IDENTITY


def test_exempt_paths_still_bypass_the_gate(tmp_data, monkeypatch):
    monkeypatch.setattr(config, "AUTH_MODE", "")
    monkeypatch.setattr(config, "UI_USER", USER)
    monkeypatch.setattr(config, "UI_PASSWORD", PASSWORD)
    from app.main import app
    client = TestClient(app)
    assert client.get("/healthz").status_code == 200
    assert client.get("/").status_code == 401
