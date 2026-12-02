from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from builders import DEFS
from conftest import small_model_dict, write_dump


@pytest.fixture
def client(tmp_data):
    from app.main import app
    return TestClient(app)


@pytest.mark.parametrize("path", ["/", "/dumps", "/fields", "/audit"])
def test_pages_render_with_empty_data_dir(client, path):
    r = client.get(path)
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]


def test_healthz(client):
    r = client.get("/healthz")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True and "version" in body


def test_index_rebuild_route_on_empty_data(client):
    r = client.post("/index/rebuild", follow_redirects=False)
    assert r.status_code == 303


def test_cross_origin_post_is_rejected(client):
    r = client.post("/index/rebuild",
                    headers={"origin": "https://evil.example"},
                    follow_redirects=False)
    assert r.status_code == 403


def test_null_origin_post_is_rejected(client):
    r = client.post("/index/rebuild", headers={"origin": "null"},
                    follow_redirects=False)
    assert r.status_code == 403


@pytest.mark.parametrize("site", ["cross-site", "same-site", "none", ""])
def test_null_origin_post_needs_same_origin_fetch_site(client, site):
    headers = {"origin": "null"}
    if site:
        headers["sec-fetch-site"] = site
    r = client.post("/index/rebuild", headers=headers, follow_redirects=False)
    assert r.status_code == 403


PROXIED = {"host": "curriculoom.example.org", "x-forwarded-proto": "https",
           "x-forwarded-host": "curriculoom.example.org",
           "x-forwarded-port": "443", "x-forwarded-for": "203.0.113.7"}


@pytest.fixture
def proxied_client(tmp_data, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "ALLOWED_HOSTS",
                        ("curriculoom.example.org", "localhost", "127.0.0.1"))
    from app.main import app
    return TestClient(app, base_url="https://curriculoom.example.org")


@pytest.mark.parametrize("origin, site, want", [
    ("https://curriculoom.example.org", "same-origin", 303),
    ("null", "same-origin", 303),
    ("null", "cross-site", 403),
    ("https://evil.example", "cross-site", 403),
    ("https://evil.example", "same-origin", 403),
])
def test_proxied_post_guard(proxied_client, origin, site, want):
    headers = dict(PROXIED, origin=origin, **{"sec-fetch-site": site})
    r = proxied_client.post("/index/rebuild", headers=headers,
                            follow_redirects=False)
    assert r.status_code == want


def test_proxied_snapshot_create_with_null_origin(proxied_client, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "SOURCE_MODE", "demo")
    headers = dict(PROXIED, origin="null", **{"sec-fetch-site": "same-origin"})
    r = proxied_client.post("/snapshot/create", headers=headers,
                            data={"programme_id": "1000",
                                  "academic_year": "2025-2026", "label": ""},
                            follow_redirects=False)
    assert r.status_code == 303


def test_same_origin_post_is_allowed(client):
    r = client.post("/index/rebuild", headers={"origin": "http://testserver"},
                    follow_redirects=False)
    assert r.status_code == 303


def test_cross_origin_get_is_untouched(client):
    r = client.get("/dumps", headers={"origin": "https://evil.example"})
    assert r.status_code == 200


GOOD_DUMP_ID = "20260914T120000Z__programme-100__good"
JUNK_DUMP_ID = "20260914T235900Z__programme-100__junk"


def _junk_manifest(dump_id: str, status: str = "failed") -> dict:
    return {"schema_version": 1, "dump_id": dump_id, "programme_id": "100",
            "label": "junk", "started_at": "2026-09-14T23:59:00+00:00",
            "finished_at": None, "status": status,
            "source_user": {}, "programme": {}, "curricula": [], "counts": {},
            "requests": [], "errors": ["boom"]}


def test_fields_page_skips_junk_newest_dump(client):
    write_dump(GOOD_DUMP_ID, model=small_model_dict())
    write_dump(JUNK_DUMP_ID, manifest=_junk_manifest(JUNK_DUMP_ID))
    r = client.get("/fields")
    assert r.status_code == 200
    assert GOOD_DUMP_ID in r.text
    assert JUNK_DUMP_ID not in r.text
    assert DEFS["course_code"][4] in r.text


def test_fields_page_prefers_complete_over_newer_incomplete(client):
    write_dump(GOOD_DUMP_ID, model=small_model_dict())
    write_dump(JUNK_DUMP_ID, model=small_model_dict(),
               manifest=_junk_manifest(JUNK_DUMP_ID, status="running"))
    r = client.get("/fields")
    assert r.status_code == 200
    assert GOOD_DUMP_ID in r.text
    assert JUNK_DUMP_ID not in r.text


def test_unknown_dump_is_404(client):
    r = client.get("/dumps/20990101T000000Z__programme-1__nope")
    assert r.status_code == 404


def test_unknown_record_is_404(client):
    write_dump(GOOD_DUMP_ID, model=small_model_dict())
    r = client.get(f"/dumps/{GOOD_DUMP_ID}/outline/424242")
    assert r.status_code == 404


def test_unknown_job_is_404(client):
    r = client.get("/jobs/deadbeef")
    assert r.status_code == 404


def test_path_traversal_attempt_is_rejected(client):
    r = client.get("/dumps/..%2F..%2Fetc")
    assert r.status_code != 200
    assert "root:" not in r.text
    r2 = client.get("/dumps/..%2F..%2F..%2F..%2F..%2Fetc%2Fpasswd")
    assert r2.status_code != 200
    assert "root:" not in r2.text


def test_user_facing_text_names_no_removed_cli_command():
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "app"
    commands = {"validate", "index", "list", "export", "export-all", "verify",
                "source", "snapshot"}
    texts = list((root / "ui" / "templates").rglob("*.html")) + [root / "api.py"]
    for path in texts:
        body = path.read_text(encoding="utf-8")
        assert not re.search(r"run normalize|normalized model", body), path
        for cmd in re.findall(r"app\.cli ([a-z][a-z-]*)", body):
            assert cmd in commands, f"{path.name} mentions a removed command: {cmd}"
