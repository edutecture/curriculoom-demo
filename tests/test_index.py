from __future__ import annotations

import pytest

from app.store import archive, index
from conftest import small_model_dict, write_dump
from builders import catalogue_of, goals_of, ilos_of, records_of


def _validation_report(dump_id: str) -> dict:
    def finding(status, scope, name, msg):
        return {"rule_id": "R06", "status": status, "scope": scope,
                "scope_name": name, "message": msg, "evidence": {"k": "v"}}
    return {
        "schema_version": 2, "dump_id": dump_id,
        "run_at": "2026-09-14T01:00:00+00:00",
        "summary": {"pass": 1, "fail": 1, "rules_run": 1,
                    "findings": 2, "worst": "fail"},
        "rules": [{"id": "R06", "title": "t", "checklist": "check 1",
                   "description": "d", "status": "fail",
                   "counts": {"pass": 1, "fail": 1},
                   "findings": [finding("fail", "course:201", "Course Alpha", "too low"),
                                finding("pass", "course:202", "Course Beta", "ok")]}],
    }


@pytest.fixture
def populated(tmp_data):
    dump_id = "20260914T120000Z__programme-100__idx"
    write_dump(dump_id, model=small_model_dict(),
               validation=_validation_report(dump_id))
    archive.audit("snapshot_stored", {"dump_id": dump_id})
    return dump_id


def test_rebuild_populates_all_tables(populated):
    counts = index.rebuild()
    model = small_model_dict()
    assert counts["dumps"] == 1
    assert counts["records"] == len(records_of(model))
    assert counts["fields"] == sum(len(i["fields"]) for i in records_of(model))
    assert counts["field_catalogue"] == len(catalogue_of(model))
    assert counts["goals"] == len(goals_of(model))
    assert counts["ilos"] == len(ilos_of(model))
    assert counts["validations"] == 1
    assert counts["findings"] == 2
    assert counts["audit"] >= 1


def test_read_helpers(populated):
    index.rebuild()
    assert index.latest_dump_id() == populated
    assert index.counts_by_status(populated) == {"fail": 1, "pass": 1}
    rows = index.dump_rows()
    assert len(rows) == 1
    assert rows[0]["programme_name"] == "Test Programme"
    assert rows[0]["source_user_email"] == "test@example.org"
    findings = index.findings_for(populated)
    assert [f["status"] for f in findings] == ["fail", "pass"]
    assert findings[0]["evidence"] == {"k": "v"}
    history = index.finding_history(scope="course:201", rule_id="R06")
    assert len(history) == 1 and history[0]["dump_id"] == populated


def test_rebuild_is_idempotent(populated):
    first = index.rebuild()
    second = index.rebuild()
    assert first == second


def test_rebuild_on_empty_data_dir(tmp_data):
    counts = index.rebuild()
    assert counts == {t: 0 for t in index.TABLES}
    assert index.latest_dump_id() is None
    assert index.counts_by_status("nope") == {}
    assert index.dump_rows() == []


def test_query_helpers_without_index_file(tmp_data):
    assert index.latest_dump_id() is None
    assert index.findings_for("x") == []
