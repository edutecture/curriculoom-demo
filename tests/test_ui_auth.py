from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import config

USER = "reviewer"
PASSWORD = "hunter2-secret"


@pytest.fixture
def open_client(tmp_data, monkeypatch):
    monkeypatch.setattr(config, "UI_PASSWORD", "")
    from app.main import app
    return TestClient(app)


@pytest.fixture
def guarded_client(tmp_data, monkeypatch):
    monkeypatch.setattr(config, "UI_USER", USER)
    monkeypatch.setattr(config, "UI_PASSWORD", PASSWORD)
    from app.main import app
    return TestClient(app)


def test_ui_open_when_password_unset(open_client):
    assert open_client.get("/").status_code == 200
    assert open_client.get("/dumps").status_code == 200


def test_no_credentials_is_401_with_challenge(guarded_client):
    r = guarded_client.get("/")
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == 'Basic realm="curriculoom"'


def test_wrong_credentials_is_401(guarded_client):
    r = guarded_client.get("/", auth=(USER, "wrong-password"))
    assert r.status_code == 401
    r2 = guarded_client.get("/", auth=("wronguser", PASSWORD))
    assert r2.status_code == 401


def test_correct_credentials_is_200(guarded_client):
    r = guarded_client.get("/", auth=(USER, PASSWORD))
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]


def test_post_route_is_also_gated(guarded_client):
    r = guarded_client.post("/index/rebuild",
                            headers={"origin": "http://testserver"},
                            follow_redirects=False)
    assert r.status_code == 401


def test_healthz_always_open(guarded_client):
    r = guarded_client.get("/healthz")
    assert r.status_code == 200
    assert r.json()["ok"] is True


def test_static_always_open(guarded_client):
    r = guarded_client.get("/static/app.css")
    assert r.status_code == 200


def test_api_surface_unaffected_by_ui_auth(guarded_client):
    r = guarded_client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json()["ok"] is True


def test_api_protected_route_not_ui_401(guarded_client, monkeypatch):
    monkeypatch.setattr(config, "API_TOKEN", "")
    r = guarded_client.get("/api/v1/dumps")
    assert r.status_code == 503
    assert "www-authenticate" not in {k.lower() for k in r.headers}
