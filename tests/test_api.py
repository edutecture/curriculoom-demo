from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import config
from conftest import small_model_dict, write_dump

TOKEN = "s3cr3t-test-token"
SNAP_ID = "20260101T000000Z__programme-100__synth"


def _auth(token: str = TOKEN) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def api_off(tmp_data, monkeypatch):
    monkeypatch.setattr(config, "API_TOKEN", "")
    from app.main import app
    return TestClient(app)


@pytest.fixture
def api(tmp_data, monkeypatch):
    write_dump(SNAP_ID, model=small_model_dict())
    monkeypatch.setattr(config, "API_TOKEN", TOKEN)
    from app.main import app
    return TestClient(app)


def test_health_unauthenticated_when_disabled(api_off):
    r = api_off.get("/api/v1/health")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["data"]["version"]
    assert body["data"]["auth_required"] is False


def test_health_unauthenticated_when_enabled(api):
    r = api.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json()["data"]["auth_required"] is True


def test_openapi_pages_off_when_ui_open(api_off):
    for path in ("/openapi.json", "/docs", "/redoc"):
        assert api_off.get(path).status_code == 404, path


def test_interactive_api_pages_are_off_behind_a_login_too():
    from app.web import application
    assert application._api_pages(ui_open=False) == {
        "docs_url": None, "redoc_url": None, "openapi_url": "/openapi.json"}
    assert application._api_pages(ui_open=True)["openapi_url"] is None


@pytest.mark.parametrize("path", [
    "/api/v1/dumps", "/api/v1/rules", "/api/v1/courses",
    f"/api/v1/dumps/{SNAP_ID}",
])
def test_protected_endpoints_503_when_token_unset(api_off, path):
    r = api_off.get(path)
    assert r.status_code == 503
    body = r.json()
    assert body["ok"] is False
    assert "CURRICULOOM_API_TOKEN" in body["error"]["message"]


def test_wrong_token_is_401(api):
    r = api.get("/api/v1/dumps", headers=_auth("nope"))
    assert r.status_code == 401
    assert r.json()["ok"] is False


def test_missing_token_when_enabled_is_401(api):
    r = api.get("/api/v1/dumps")
    assert r.status_code == 401


def test_non_ascii_token_is_401_not_500(api):
    r = api.get("/api/v1/dumps", headers={"Authorization": "Bearer caf\u00e9".encode("latin-1")})
    assert r.status_code == 401


def test_non_bearer_scheme_is_401(api):
    r = api.get("/api/v1/dumps", headers={"Authorization": f"Basic {TOKEN}"})
    assert r.status_code == 401


def test_rules_catalogue(api):
    r = api.get("/api/v1/rules", headers=_auth())
    assert r.status_code == 200
    data = r.json()["data"]
    ids = [rule["id"] for rule in data["rules"]]
    assert ids == sorted(ids)
    from app.validation import selection
    assert set(ids) == set(selection.available_ids())
    assert data["count"] == len(ids)
    first = data["rules"][0]
    assert "source" in first and first["title"]

    assert all(rule["group"] in ("reviewer", "consistency") for rule in data["rules"])
    assert all(isinstance(rule["order"], int) for rule in data["rules"])
    reviewer = [r["order"] for r in data["rules"] if r["group"] == "reviewer"]
    consistency = [r["order"] for r in data["rules"] if r["group"] == "consistency"]
    if reviewer and consistency:
        assert min(consistency) > max(reviewer)


def test_unknown_dump_is_404(api):
    r = api.get("/api/v1/dumps/20990101T000000Z__programme-1__nope", headers=_auth())
    assert r.status_code == 404
    assert r.json()["ok"] is False


def test_unknown_job_is_404(api):
    r = api.get("/api/v1/jobs/deadbeefcafe", headers=_auth())
    assert r.status_code == 404


@pytest.mark.parametrize("bad", [
    "..%2F..%2Fetc",
    "..%2F..%2F..%2F..%2F..%2Fetc%2Fpasswd",
    "not-a-dump-id",
    f"{SNAP_ID}%2F..%2F..",
])
def test_dump_path_traversal_is_rejected(api, bad):
    r = api.get(f"/api/v1/dumps/{bad}", headers=_auth())
    assert r.status_code == 404
    assert "root:" not in r.text


def test_dump_model_traversal_is_rejected(api):
    r = api.get("/api/v1/dumps/..%2F..%2Fetc/model", headers=_auth())
    assert r.status_code == 404


def test_unlabeled_collision_dump_id_is_served(tmp_data, monkeypatch):
    monkeypatch.setattr(config, "API_TOKEN", TOKEN)
    from app.main import app
    client = TestClient(app)
    dump_id = "20260101T000000Z__programme-99-2"
    write_dump(dump_id, model=small_model_dict())
    listed = client.get("/api/v1/dumps", headers=_auth()).json()["data"]["dumps"]
    assert dump_id in [d["id"] for d in listed]
    assert client.get(f"/api/v1/dumps/{dump_id}", headers=_auth()).status_code == 200
    assert client.get(f"/api/v1/dumps/{dump_id}/model",
                      headers=_auth()).status_code == 200


@pytest.mark.parametrize("word", ["programme", "anyword"])
def test_a_folder_named_with_another_word_is_served(tmp_data, monkeypatch, word):
    monkeypatch.setattr(config, "API_TOKEN", TOKEN)
    from app.main import app
    client = TestClient(app)
    dump_id = f"20260101T000000Z__{word}-99__demo"
    write_dump(dump_id, model=small_model_dict())
    assert client.get(f"/api/v1/dumps/{dump_id}", headers=_auth()).status_code == 200


def test_dump_create_writes_the_programme_word(tmp_data):
    from app.store import archive
    assert "__programme-4242" in archive.Dump.create("4242").dump_id


def test_validation_with_no_checks_selected_writes_no_empty_report(api, tmp_data, monkeypatch):
    monkeypatch.setattr(config, "RULES", "none")
    r = api.get(f"/api/v1/dumps/{SNAP_ID}/validation", headers=_auth())
    assert r.status_code == 409
    assert "No checks are selected" in r.json()["error"]["message"]
    assert not (config.DUMPS_DIR / SNAP_ID / "validation.json").exists()
