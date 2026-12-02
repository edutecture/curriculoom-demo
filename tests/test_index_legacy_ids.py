from __future__ import annotations

import sqlite3

import pytest

from app.store import index
from app.validation import selection
from conftest import small_model_dict, write_dump

DUMP_ID = "20260101T000000Z__programme-100__legacy"
NEW_IDS = ["R04", "R05", "R06", "R07", "R12"]


@pytest.fixture(autouse=True)
def all_rules_on_disk(monkeypatch):
    monkeypatch.setattr(selection, "available_ids", lambda: list(NEW_IDS))


def _v1_validation() -> dict:
    rules = []
    for rid in ("R06", "R12", "R17"):
        rules.append({
            "id": rid, "title": f"title {rid}", "checklist": "", "group": "reviewer",
            "order": 1, "description": "d", "status": "fail", "counts": {"fail": 1},
            "findings": [{"rule_id": rid, "status": "fail", "scope": "course:201",
                          "scope_name": "Course Alpha", "message": f"finding of {rid}",
                          "evidence": {}}],
        })
    return {"dump_id": DUMP_ID, "run_at": "2026-01-01T00:00:00+00:00",
            "rules": rules, "rules_selected": ["R06", "R12", "R17"],
            "rules_run_ids": ["R06", "R12", "R17"],
            "summary": {"fail": 3, "rules_run": 3, "findings": 3,
                        "worst": "fail", "complete": True}}


@pytest.fixture
def legacy_dump(tmp_data):
    return write_dump(DUMP_ID, model=small_model_dict(), validation=_v1_validation())


def _index_rule_findings(db_path=None) -> list[tuple]:
    return sorted((f["rule_id"], f["message"]) for f in index.findings_for(DUMP_ID, db_path=db_path))


def test_rebuild_from_scheme1_files_indexes_scheme2_ids(legacy_dump):
    counts = index.rebuild()
    assert counts["findings"] == 2
    got = _index_rule_findings()
    assert got == [("R04", "finding of R06"), ("R12", "finding of R12")]
    assert all(msg != "finding of R17" for _, msg in got)


def test_fresh_index_is_stamped_with_the_current_version(legacy_dump, tmp_data):
    index.rebuild()
    con = sqlite3.connect(tmp_data / "index.sqlite")
    try:
        assert con.execute("PRAGMA user_version").fetchone()[0] == index.INDEX_VERSION == 4
    finally:
        con.close()


def test_index_built_before_the_change_is_rebuilt_on_read(legacy_dump, tmp_data):
    db = tmp_data / "index.sqlite"
    index.rebuild()
    con = sqlite3.connect(db)
    con.execute("PRAGMA user_version = 0")
    con.execute("UPDATE findings SET rule_id = 'R04', message = 'STALE'")
    con.commit()
    con.close()

    got = _index_rule_findings()
    assert got == [("R04", "finding of R06"), ("R12", "finding of R12")]
    con = sqlite3.connect(db)
    try:
        assert con.execute("PRAGMA user_version").fetchone()[0] == 4
    finally:
        con.close()


def test_stale_index_that_cannot_be_rebuilt_reads_empty(legacy_dump, tmp_data, monkeypatch):
    db = tmp_data / "index.sqlite"
    index.rebuild()
    con = sqlite3.connect(db)
    con.execute("PRAGMA user_version = 0")
    con.commit()
    con.close()

    def refuse(*args, **kwargs):
        raise OSError("read-only file system")
    monkeypatch.setattr(index, "rebuild", refuse)
    assert index.findings_for(DUMP_ID) == []
    assert index.latest_dump_id() is None


def test_foreign_index_file_reads_empty_and_is_untouched(tmp_data):
    db = tmp_data / "index.sqlite"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE other (x TEXT)")
    con.commit()
    con.close()
    assert index.findings_for(DUMP_ID) == []
    assert index.dump_rows() == []
    con = sqlite3.connect(db)
    try:
        assert con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall() == [("other",)]
    finally:
        con.close()
