from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import cli, config
from conftest import small_model_dict, write_dump

TOKEN = "dashboard-token"
GOOD = "20260101T000000Z__programme-100__good"
BAD = "20260201T000000Z__programme-100__bad"


@pytest.fixture
def client(tmp_data, monkeypatch):
    monkeypatch.setattr(config, "API_TOKEN", TOKEN)
    from app.main import app
    return TestClient(app)


def test_dashboard_renders_no_dict_method(client):
    write_dump(GOOD, model=small_model_dict(),
               manifest={"schema_version": 1, "dump_id": GOOD, "programme_id": "100",
                         "started_at": "2026-01-01T00:00:00+00:00",
                         "finished_at": "2026-01-01T00:00:30+00:00",
                         "status": "complete", "programme": {"name": "P"},
                         "counts": {"records": 7}, "requests": [], "errors": []})
    page = client.get("/").text
    assert "built-in method" not in page
    assert "<b>7</b><span>records</span>" in page


def _truncate_model(dump):
    p = dump.path / "model.json"
    p.write_text(p.read_text(encoding="utf-8")[:40], encoding="utf-8")


def test_truncated_model_is_skipped_by_aggregate_views(client):
    write_dump(GOOD, model=small_model_dict())
    bad = write_dump(BAD, model=small_model_dict())
    _truncate_model(bad)
    for path in ("/courses", "/courses/DEMO-01", "/fields", "/", "/compare"):
        assert client.get(path).status_code == 200, path
    r = client.get("/api/v1/courses", headers={"Authorization": f"Bearer {TOKEN}"})
    assert r.status_code == 200
    dumps = client.get("/dumps")
    assert dumps.status_code == 200 and "unreadable" in dumps.text
    assert client.get(f"/dumps/{BAD}").status_code == 409
    assert client.get(f"/api/v1/dumps/{BAD}/model",
                      headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 409
    assert client.get(f"/dumps/{GOOD}").status_code == 200


@pytest.mark.parametrize("referer,expected", [
    ("http://h//evil.example/x", "/"),
    ("//evil.example/x", "/"),
    ("http://h/dumps?x=1", "/dumps"),
    ("/audit", "/audit"),
])
def test_index_rebuild_redirect_is_local(client, referer, expected):
    r = client.post("/index/rebuild", headers={"Referer": referer}, follow_redirects=False)
    assert r.status_code == 303
    loc = r.headers["location"]
    assert not loc.startswith("//")
    assert loc.split("?")[0] == expected


def _manifest(dump_id, status):
    return {"schema_version": 1, "dump_id": dump_id, "programme_id": "100",
            "started_at": "2026-01-01T00:00:00+00:00", "status": status,
            "programme": {"name": "P"}, "counts": {}, "requests": [], "errors": []}


@pytest.mark.parametrize("status", ["running", "failed", "paused", ""])
def test_api_validation_refuses_incomplete_snapshot(client, status):
    d = write_dump(GOOD, model=small_model_dict(), manifest=_manifest(GOOD, status))
    r = client.get(f"/api/v1/dumps/{GOOD}/validation",
                   headers={"Authorization": f"Bearer {TOKEN}"})
    assert r.status_code == 409 and r.json()["ok"] is False
    assert not (d.path / "validation.json").exists()


def test_api_validation_still_runs_for_complete_snapshot(client):
    d = write_dump(GOOD, model=small_model_dict(), manifest=_manifest(GOOD, "complete"))
    r = client.get(f"/api/v1/dumps/{GOOD}/validation",
                   headers={"Authorization": f"Bearer {TOKEN}"})
    assert r.status_code == 200
    assert (d.path / "validation.json").exists()


def test_verify_with_no_raw_files_does_not_claim_clean(tmp_data, capsys):
    write_dump(GOOD, model=small_model_dict())
    rc = cli.main(["verify", GOOD])
    out = capsys.readouterr().out
    assert rc == 0
    assert "0 files checked (no raw evidence archived)" in out
    assert "verified clean" not in out


@pytest.mark.parametrize("path", ["/", "/healthz"])
def test_head_is_answered_like_get(client, path):
    r = client.head(path)
    assert r.status_code == 200 and r.content == b""
