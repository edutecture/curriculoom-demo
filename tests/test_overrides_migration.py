from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

import pytest

from app import config
from app.store import overrides

AY = "2026-2027"
CODE = "DEMO-101"

LEGACY_TABLE = """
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
    actor           TEXT NOT NULL DEFAULT '',
    actor_method    TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (academic_year, course_code, rule_id, finding_key)
);
"""


def _make_legacy(path: Path, rows: list[tuple[str, str]]) -> None:
    con = sqlite3.connect(path)
    con.executescript(LEGACY_TABLE)
    for rule_id, note in rows:
        con.execute(
            "INSERT INTO overrides (academic_year, course_code, rule_id, finding_key, "
            "active, created_at, updated_at, note) VALUES (?,?,?,?,1,'t','t',?)",
            (AY, CODE, rule_id, "", note))
    con.commit()
    con.close()


def _version(path: Path) -> int:
    con = sqlite3.connect(path)
    try:
        return con.execute("PRAGMA user_version").fetchone()[0]
    finally:
        con.close()


def _rows(path: Path, table: str = "overrides") -> list[tuple]:
    con = sqlite3.connect(path)
    try:
        return con.execute(
            f"SELECT rule_id, finding_key, note FROM {table} "
            "ORDER BY rule_id, finding_key").fetchall()
    finally:
        con.close()


def _has_table(path: Path, name: str) -> bool:
    con = sqlite3.connect(path)
    try:
        return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name = ?",
                           (name,)).fetchone() is not None
    finally:
        con.close()


def _migration_events() -> list[dict]:
    if not config.AUDIT_LOG.exists():
        return []
    out = []
    for line in config.AUDIT_LOG.read_text(encoding="utf-8").splitlines():
        entry = json.loads(line)
        if entry["event"] == "rule_ids_migrated":
            out.append(entry)
    return out


@pytest.fixture
def store(tmp_data) -> Path:
    path = config.OVERRIDES_DB
    _make_legacy(path, [
        ("R06", "old R06 = new R04"),
        ("R10", "old R10 = new R05"),
        ("R12", "old R12 = new R12"),
        ("R17", "old R17 retired"),
        ("R13", "old R13 = new R06"),
    ])
    return path


def test_collision_chain_renumbers_without_loss(store):
    assert overrides.get_override(AY, CODE, "R04", "")["note"] == "old R06 = new R04"
    assert overrides.get_override(AY, CODE, "R05", "")["note"] == "old R10 = new R05"
    assert overrides.get_override(AY, CODE, "R12", "")["note"] == "old R12 = new R12"
    assert overrides.get_override(AY, CODE, "R06", "")["note"] == "old R13 = new R06"
    assert _rows(store) == [
        ("R04", "", "old R06 = new R04"),
        ("R05", "", "old R10 = new R05"),
        ("R06", "", "old R13 = new R06"),
        ("R12", "", "old R12 = new R12"),
    ]
    assert _version(store) == overrides.SCHEMA_VERSION == 2


def test_retired_rows_are_moved_not_deleted(store):
    overrides.is_excluded(AY, CODE, "R12", "")
    assert _rows(store, "overrides_retired") == [("R17", "", "old R17 retired")]
    con = sqlite3.connect(store)
    try:
        retired_at = con.execute("SELECT retired_at FROM overrides_retired").fetchone()[0]
    finally:
        con.close()
    assert retired_at
    notes = [r["note"] for r in overrides.overrides_for(AY, CODE).values()]
    assert "old R17 retired" not in notes


def test_migration_is_idempotent_and_audited_once(store, tmp_data):
    config.AUDIT_LOG.parent.mkdir(parents=True, exist_ok=True)
    config.AUDIT_LOG.write_text('{"ts":"t","event":"earlier","source_user":{},"detail":{}}\n',
                                encoding="utf-8")
    overrides.is_excluded(AY, CODE, "R12", "")
    rows_once = _rows(store)
    moved_once = _rows(store, "overrides_retired")

    overrides.set_override(AY, CODE, "R07", "", now="2026-07-01T00:00:00+00:00")
    overrides.overrides_for(AY, CODE)
    overrides.is_excluded(AY, CODE, "R12", "")

    assert [r for r in _rows(store) if r[0] != "R07"] == rows_once
    assert _rows(store, "overrides_retired") == moved_once
    assert _version(store) == 2
    events = _migration_events()
    assert len(events) == 1
    assert events[0]["detail"] == {"retired_moved": 1, "renumbered": 3,
                                   "from_version": 0}
    first = config.AUDIT_LOG.read_text(encoding="utf-8").splitlines()[0]
    assert first.startswith('{"ts":"t","event":"earlier"')


def test_fresh_store_starts_at_version_2_without_a_migration_event(tmp_data):
    overrides.set_override(AY, CODE, "R04", "", now="t")
    assert _version(config.OVERRIDES_DB) == 2
    assert _migration_events() == []
    assert overrides.is_excluded(AY, CODE, "R04", "") is True


def test_first_read_translates_before_any_write(store):
    got = overrides.overrides_for(AY, CODE)
    assert set(got) == {("R04", ""), ("R05", ""), ("R06", ""), ("R12", "")}
    assert _version(store) == 2


def test_read_only_store_returns_translated_ids_and_is_not_written(store):
    if os.geteuid() == 0:
        pytest.skip("root ignores file permissions")
    before = store.read_bytes()
    os.chmod(store, 0o444)
    try:
        got = overrides.overrides_for(AY, CODE)
        assert set(got) == {("R04", ""), ("R05", ""), ("R06", ""), ("R12", "")}
        assert got[("R04", "")]["note"] == "old R06 = new R04"
        assert overrides.is_excluded(AY, CODE, "R05", "") is True
        assert overrides.get_override(AY, CODE, "R04", "")["note"] == "old R06 = new R04"
    finally:
        os.chmod(store, 0o644)
    assert store.read_bytes() == before
    assert _version(store) == 0


def test_failed_migration_rolls_back_and_reads_still_translate(store, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("simulated failure mid-migration")
    monkeypatch.setattr(overrides, "_renumber", boom)
    before = _rows(store)
    got = overrides.overrides_for(AY, CODE)
    assert ("R04", "") in got and ("R05", "") in got
    assert _version(store) == 0
    assert _rows(store) == before
    assert not _has_table(store, "overrides_retired")


def test_foreign_file_reads_empty_and_is_not_written(tmp_data):
    path = config.OVERRIDES_DB
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE other (x TEXT)")
    con.execute("INSERT INTO other VALUES ('keep me')")
    con.commit()
    con.close()
    assert overrides.get_override(AY, CODE, "R04", "") is None
    assert overrides.overrides_for(AY, CODE) == {}
    assert overrides.is_excluded(AY, CODE, "R05", "") is False
    assert _version(path) == 0
    assert not _has_table(path, "overrides")
    con = sqlite3.connect(path)
    try:
        assert con.execute("SELECT x FROM other").fetchall() == [("keep me",)]
    finally:
        con.close()
