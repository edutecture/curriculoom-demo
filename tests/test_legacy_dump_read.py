from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import config
from app.store.archive import Dump
from app.validation import selection
from app.validation.engine import run_validation
from conftest import small_model_dict, write_dump

TOKEN = "s3cr3t-test-token"
SNAP_ID = "20260101T000000Z__programme-100__legacy"
OLD_IDS = ["R06", "R10", "R12", "R13", "R14", "R17"]
NEW_IDS = ["R04", "R05", "R06", "R07", "R12"]
RETIRED = {"R17"}


def _v1_validation() -> dict:
    old_ids = list(OLD_IDS)
    rules = []
    for rid in old_ids:
        finding = {"rule_id": rid, "status": "fail", "scope": "course:201",
                   "scope_name": "Course Alpha", "message": f"finding of {rid}",
                   "evidence": {}}
        rules.append({"id": rid, "title": f"title {rid}", "checklist": "",
                      "group": "reviewer", "order": 1, "description": "d",
                      "status": "fail", "counts": {"fail": 1},
                      "findings": [finding]})
    return {
        "dump_id": SNAP_ID, "run_at": "2026-01-01T00:00:00+00:00",
        "rules": rules, "rules_selected": old_ids, "rules_run_ids": old_ids,
        "summary": {"fail": 6, "rules_run": 6, "findings": 6,
                    "worst": "fail", "complete": True},
    }


@pytest.fixture(autouse=True)
def all_rules_on_disk(monkeypatch):
    monkeypatch.setattr(selection, "available_ids", lambda: list(NEW_IDS))


@pytest.fixture
def legacy_dump(tmp_data):
    dump = write_dump(SNAP_ID, model=small_model_dict(),
                      validation=_v1_validation())
    return dump


def test_dump_validation_reads_scheme1_as_scheme2(legacy_dump):
    report = Dump(legacy_dump.path).validation()
    assert report["schema_version"] == 2
    assert [r["id"] for r in report["rules"]] == NEW_IDS
    assert report["rules_run_ids"] == NEW_IDS
    assert {f["rule_id"] for r in report["rules"] for f in r["findings"]} == set(NEW_IDS)
    r04 = next(r for r in report["rules"] if r["id"] == "R04")
    assert r04["findings"][0]["message"] == "finding of R06"
    assert report["summary"]["rules_run"] == 5
    assert report["summary"]["findings"] == 5
    assert report["summary"]["complete"] is True


def test_stored_validation_file_is_left_as_written(legacy_dump):
    path = legacy_dump.path / "validation.json"
    before = path.read_bytes()
    Dump(legacy_dump.path).validation()
    assert path.read_bytes() == before


def test_api_validation_shows_new_ids(legacy_dump, monkeypatch):
    monkeypatch.setattr(config, "API_TOKEN", TOKEN)
    from app.main import app
    client = TestClient(app)
    r = client.get(f"/api/v1/dumps/{SNAP_ID}/validation",
                   headers={"Authorization": f"Bearer {TOKEN}"})
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert [rule["id"] for rule in data["rules"]] == NEW_IDS
    assert data["schema_version"] == 2
    messages = [f["message"] for rule in data["rules"] for f in rule["findings"]]
    assert set(messages).isdisjoint({f"finding of {r}" for r in RETIRED})


def test_validation_page_shows_new_ids(legacy_dump):
    from app.main import app
    client = TestClient(app)
    r = client.get(f"/dumps/{SNAP_ID}/validation")
    assert r.status_code == 200
    assert "finding of R17" not in r.text
    assert "finding of R06" in r.text


def test_selection_apply_still_drops_unselected_translated_rules(legacy_dump, monkeypatch):
    monkeypatch.setattr(config, "RULES", "R04,R06")
    report = Dump(legacy_dump.path).validation()
    assert [r["id"] for r in report["rules"]] == ["R04", "R06"]
    assert report["summary"]["rules_run"] == 2


def test_engine_stamps_schema_version_2(tmp_data):
    dump = write_dump("20260102T000000Z__programme-100__fresh",
                      model=small_model_dict())
    report = run_validation(dump)
    assert report["schema_version"] == 2
    assert set(r["id"] for r in report["rules"]) <= set(selection.available_ids())
    assert report["rules_run_ids"] == sorted(
        r["id"] for r in report["rules"])
