from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config

FORM = {"content-type": "application/x-www-form-urlencoded"}


@pytest.fixture
def client(tmp_data, monkeypatch):
    from app.main import app
    monkeypatch.setattr(config, "AUTH_MODE", "")
    monkeypatch.setattr(config, "UI_PASSWORD", "")
    monkeypatch.setattr(config, "MAX_BODY_BYTES", 1000)
    return TestClient(app)


POSTS = ["/dumps/none/overrides", "/reports", "/snapshot/create",
         "/index/rebuild", "/dumps/none/validate"]
FORM_POSTS = POSTS[:3]


def test_default_is_one_mebibyte():
    assert config.MAX_BODY_BYTES == 1024 * 1024


def test_env_override():
    root = Path(__file__).resolve().parents[1]
    out = subprocess.run(
        [sys.executable, "-I", "-B", "-c",
         "import sys; sys.path.insert(0, sys.argv[1]);"
         "from app import config; print(config.MAX_BODY_BYTES)", str(root)],
        env={**os.environ, "CURRICULOOM_MAX_BODY_BYTES": "4096"},
        capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "4096"


@pytest.mark.parametrize("path", POSTS)
def test_content_length_over_cap_is_413(client, path):
    r = client.post(path, data={"x": "a" * 5000}, follow_redirects=False)
    assert r.status_code == 413
    assert "too large" in r.text.lower()


@pytest.mark.parametrize("path", FORM_POSTS)
def test_streamed_body_over_cap_is_413(client, path):
    def chunks():
        for _ in range(10):
            yield b"x=" + b"a" * 500 + b"&"
    r = client.post(path, content=chunks(), follow_redirects=False, headers=FORM)
    assert r.status_code == 413
    assert "too large" in r.text.lower()


def test_body_within_cap_reaches_the_handler(client):
    r = client.post("/dumps/none/overrides", data={"rule_id": "R04"},
                    follow_redirects=False)
    assert r.status_code in (302, 303, 307)


def test_streamed_body_within_cap_reaches_the_handler(client):
    def chunks():
        yield b"rule_id=R04&"
        yield b"course_code=X"
    r = client.post("/dumps/none/overrides", content=chunks(),
                    follow_redirects=False, headers=FORM)
    assert r.status_code in (302, 303, 307)


def test_exactly_at_cap_is_allowed_one_over_is_not(client):
    body = b"a=" + b"b" * 998
    assert len(body) == 1000
    r = client.post("/dumps/none/overrides", content=body,
                    follow_redirects=False, headers=FORM)
    assert r.status_code != 413
    r = client.post("/dumps/none/overrides", content=body + b"c",
                    follow_redirects=False, headers=FORM)
    assert r.status_code == 413


def test_zero_disables_the_cap(client, monkeypatch):
    monkeypatch.setattr(config, "MAX_BODY_BYTES", 0)
    r = client.post("/dumps/none/overrides", data={"x": "a" * 5000},
                    follow_redirects=False)
    assert r.status_code != 413


def test_get_is_not_limited(client):
    assert client.get("/healthz").status_code == 200


def test_413_carries_the_security_headers(client):
    r = client.post("/reports", data={"x": "a" * 5000})
    assert r.status_code == 413
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert "content-security-policy" in r.headers


def test_streamed_413_carries_the_security_headers(client):
    def chunks():
        for _ in range(10):
            yield b"x=" + b"a" * 500 + b"&"
    r = client.post("/reports", content=chunks(), headers=FORM)
    assert r.status_code == 413
    assert r.headers.get("x-content-type-options") == "nosniff"


def test_413_comes_before_the_auth_check(tmp_data, monkeypatch):
    from app.main import app
    monkeypatch.setattr(config, "AUTH_MODE", "basic")
    monkeypatch.setattr(config, "UI_USER", "reviewer")
    monkeypatch.setattr(config, "UI_PASSWORD", "hunter2-secret")
    monkeypatch.setattr(config, "MAX_BODY_BYTES", 1000)
    r = TestClient(app).post("/reports", data={"x": "a" * 5000})
    assert r.status_code == 413


def test_api_posts_are_capped_too(client):
    r = client.post("/api/v1/dumps", content=b"x" * 5000)
    assert r.status_code == 413
