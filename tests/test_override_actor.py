from __future__ import annotations

import sqlite3

import pytest

from conftest import flagged_model_dict, write_dump
from app.store import overrides

AY = "2026-2027"
CODE = "DEMO-01"

DUMP_ID = "20261001T000000Z__programme-100__actor"
DUMP_CODE = "DEMO-01"


def _manifest(ay: str) -> dict:
    return {
        "schema_version": 1, "dump_id": "x", "programme_id": "100", "label": "synth",
        "started_at": "2026-09-14T00:00:00+00:00",
        "finished_at": "2026-09-14T00:00:30+00:00", "status": "complete",
        "source_user": {"name": "Test User", "email": "t@example.org"},
        "academic_year": ay,
        "programme": {"id": "100", "name": "Test Programme"},
        "curricula": [{"curriculum_ref": "90412"}],
        "counts": {}, "requests": [], "errors": [],
    }


@pytest.fixture
def validated_dump(tmp_data):
    from app.validation.engine import run_validation

    dump = write_dump(DUMP_ID, model=flagged_model_dict(), manifest=_manifest(AY))
    dump.write_validation(run_validation(dump))
    return dump


def _columns(db_path) -> set[str]:
    con = sqlite3.connect(db_path)
    try:
        return {r[1] for r in con.execute("PRAGMA table_info(overrides)")}
    finally:
        con.close()


def test_fresh_schema_has_the_actor_columns(tmp_path):
    db = tmp_path / "overrides.sqlite"
    overrides.set_override(AY, CODE, "R06", "", db_path=db)
    assert {"actor", "actor_method"} <= _columns(db)


def test_actor_is_stored_and_read_back(tmp_path):
    db = tmp_path / "overrides.sqlite"
    overrides.set_override(AY, CODE, "R06", "", actor="reviewer",
                           actor_method="basic", db_path=db)
    row = overrides.get_override(AY, CODE, "R06", "", db_path=db)
    assert row["actor"] == "reviewer"
    assert row["actor_method"] == "basic"


def test_unknown_actor_reads_as_empty_never_as_a_guess(tmp_path):
    db = tmp_path / "overrides.sqlite"
    overrides.set_override(AY, CODE, "R06", "", db_path=db)
    row = overrides.get_override(AY, CODE, "R06", "", db_path=db)
    assert row["actor"] == ""
    assert row["actor_method"] == ""


def test_migration_is_additive_and_preserves_existing_rows(tmp_path):
    db = tmp_path / "overrides.sqlite"
    con = sqlite3.connect(db)
    con.executescript("""
        CREATE TABLE overrides (
            academic_year   TEXT NOT NULL,
            course_code      TEXT NOT NULL,
            rule_id         TEXT NOT NULL,
            finding_key     TEXT NOT NULL,
            active          INTEGER NOT NULL DEFAULT 1,
            created_at      TEXT,
            updated_at      TEXT,
            note            TEXT,
            source_user_json TEXT,
            PRIMARY KEY (academic_year, course_code, rule_id, finding_key)
        );
    """)
    con.execute(
        "INSERT INTO overrides (academic_year, course_code, rule_id, finding_key,"
        " active, created_at, note) VALUES (?,?,?,?,1,'2026-01-01','legacy')",
        (AY, CODE, "R12", ""))
    con.commit()
    con.close()

    overrides.set_override(AY, CODE, "R06", "", actor="reviewer",
                           actor_method="basic", db_path=db)

    assert {"actor", "actor_method"} <= _columns(db)
    legacy = overrides.get_override(AY, CODE, "R12", "", db_path=db)
    assert legacy["note"] == "legacy"
    assert legacy["actor"] == ""
    assert overrides.is_excluded(AY, CODE, "R12", "", db_path=db) is True


def test_migration_is_idempotent(tmp_path):
    db = tmp_path / "overrides.sqlite"
    for _ in range(3):
        overrides.set_override(AY, CODE, "R06", "", actor="reviewer",
                               actor_method="basic", db_path=db)
    row = overrides.get_override(AY, CODE, "R06", "", db_path=db)
    assert row["actor"] == "reviewer"
    assert len(overrides.overrides_for(AY, CODE, db_path=db)) == 1


def test_toggling_off_keeps_created_at_and_updates_the_actor(tmp_path):
    db = tmp_path / "overrides.sqlite"
    overrides.set_override(AY, CODE, "R06", "", active=True, actor="first",
                           actor_method="basic", now="2026-01-01T00:00:00+00:00",
                           db_path=db)
    overrides.set_override(AY, CODE, "R06", "", active=False, actor="second",
                           actor_method="basic", now="2026-02-01T00:00:00+00:00",
                           db_path=db)
    row = overrides.get_override(AY, CODE, "R06", "", db_path=db)
    assert row["created_at"] == "2026-01-01T00:00:00+00:00"
    assert row["updated_at"] == "2026-02-01T00:00:00+00:00"
    assert row["actor"] == "second"
    assert row["active"] == 0


def test_set_exclusion_records_the_request_identity_not_the_manifest(
        validated_dump, monkeypatch):
    from fastapi.testclient import TestClient

    from app import config
    from app.main import app

    monkeypatch.setattr(config, "AUTH_MODE", "")
    monkeypatch.setattr(config, "UI_PASSWORD", "")
    client = TestClient(app)

    r = client.post(f"/dumps/{DUMP_ID}/overrides",
                    data={"rule_id": "R06", "course_code": DUMP_CODE,
                          "finding_key": "", "active": "1", "next": "/courses"},
                    follow_redirects=False)
    assert r.status_code in (302, 303, 307)

    row = overrides.get_override(AY, DUMP_CODE, "R06", "")
    assert row is not None, "the acknowledgement was not recorded"
    assert row["actor"] == "local"
    assert row["actor_method"] == "open"
    assert "Test User" in (row["source_user_json"] or "")


def test_actor_under_basic_auth_is_the_authenticated_user(
        validated_dump, monkeypatch):
    from fastapi.testclient import TestClient

    from app import config
    from app.main import app

    monkeypatch.setattr(config, "AUTH_MODE", "basic")
    monkeypatch.setattr(config, "UI_USER", "reviewer")
    monkeypatch.setattr(config, "UI_PASSWORD", "hunter2-secret")
    client = TestClient(app)

    r = client.post(f"/dumps/{DUMP_ID}/overrides",
                    data={"rule_id": "R06", "course_code": DUMP_CODE,
                          "finding_key": "", "active": "1", "next": "/courses"},
                    auth=("reviewer", "hunter2-secret"), follow_redirects=False)
    assert r.status_code in (302, 303, 307)

    row = overrides.get_override(AY, DUMP_CODE, "R06", "")
    assert row["actor"] == "reviewer"
    assert row["actor_method"] == "basic"
