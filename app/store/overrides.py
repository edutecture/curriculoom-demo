from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from app import config, extensions
from app.store import archive
from app.validation import legacy_ids

SCHEMA_VERSION = 2

_COLUMNS = ("academic_year", "course_code", "rule_id", "finding_key", "active",
            "created_at", "updated_at", "note", "source_user_json",
            "actor", "actor_method")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS overrides (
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

_ADDED_COLUMNS = (
    ("actor", "TEXT NOT NULL DEFAULT ''"),
    ("actor_method", "TEXT NOT NULL DEFAULT ''"),
)

_AY_RE = re.compile(r"^(\d{4})-(\d{4})$")


def _connect(db_path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    return con


_RETIRED_TABLE = """
CREATE TABLE IF NOT EXISTS overrides_retired (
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
    retired_at      TEXT NOT NULL,
    PRIMARY KEY (academic_year, course_code, rule_id, finding_key)
);
"""


def _user_version(con: sqlite3.Connection) -> int:
    return con.execute("PRAGMA user_version").fetchone()[0]


def _table_exists(con: sqlite3.Connection, name: str) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                       (name,)).fetchone() is not None


def ensure_schema(con: sqlite3.Connection) -> None:
    extensions.migrate_store("overrides", con)
    fresh = not _table_exists(con, "overrides")
    con.executescript(_SCHEMA)
    have = {row[1] for row in con.execute("PRAGMA table_info(overrides)")}
    for column, decl in _ADDED_COLUMNS:
        if column not in have:
            con.execute(f"ALTER TABLE overrides ADD COLUMN {column} {decl}")
    if fresh:
        con.commit()
        con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        con.commit()
    else:
        _upgrade_ids(con)


def _upgrade_ids(con: sqlite3.Connection) -> Optional[dict]:
    if _user_version(con) >= SCHEMA_VERSION:
        return None
    con.commit()
    con.execute("BEGIN IMMEDIATE")
    try:
        before = _user_version(con)
        if before >= SCHEMA_VERSION:
            con.rollback()
            return None
        moved = _move_retired(con)
        renumbered = _renumber(con)
        con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        con.commit()
    except BaseException:
        con.rollback()
        raise
    counts = {"retired_moved": moved, "renumbered": renumbered,
              "from_version": before}
    archive.audit("rule_ids_migrated", counts)
    return counts


def _move_retired(con: sqlite3.Connection) -> int:
    con.execute(_RETIRED_TABLE)
    retired = sorted(legacy_ids.RETIRED_V1)
    marks = ",".join("?" * len(retired))
    count = con.execute(f"SELECT COUNT(*) FROM overrides WHERE rule_id IN ({marks})",
                        retired).fetchone()[0]
    if count:
        have = [row[1] for row in con.execute("PRAGMA table_info(overrides)")]
        kept = {row[1] for row in con.execute("PRAGMA table_info(overrides_retired)")}
        extra = [c for c in have if c not in _COLUMNS]
        for column in extra:
            if column not in kept:
                con.execute(f'ALTER TABLE overrides_retired ADD COLUMN "{column}"')
        cols = ", ".join([*_COLUMNS, *(f'"{c}"' for c in extra)])
        con.execute(
            f"INSERT INTO overrides_retired ({cols}, retired_at) "
            f"SELECT {cols}, ? FROM overrides WHERE rule_id IN ({marks})",
            (_now(None), *retired))
        con.execute(f"DELETE FROM overrides WHERE rule_id IN ({marks})", retired)
    return count


def _renumber(con: sqlite3.Connection) -> int:
    mapping = dict(legacy_ids.RENAMED_V1_TO_V2)
    moving = [old for old, new in mapping.items() if old != new]
    marks = ",".join("?" * len(moving))
    changed = con.execute(f"SELECT COUNT(*) FROM overrides WHERE rule_id IN ({marks})",
                          moving).fetchone()[0]
    con.execute("UPDATE overrides SET rule_id = '~' || rule_id")
    whens = " ".join("WHEN ? THEN ?" for _ in mapping)
    params: list[str] = []
    for old, new in mapping.items():
        params.extend(("~" + old, new))
    con.execute(f"UPDATE overrides SET rule_id = CASE rule_id {whens} "
                "ELSE substr(rule_id, 2) END", params)
    return changed


def _upgrade_file(db_path: Path) -> None:
    con = _connect(db_path)
    try:
        if _user_version(con) >= SCHEMA_VERSION or not _table_exists(con, "overrides"):
            return
        ensure_schema(con)
    finally:
        con.close()


def _open_read(db_path: Path) -> Optional[sqlite3.Connection]:
    try:
        _upgrade_file(db_path)
        return _connect(db_path)
    except Exception:  # noqa: BLE001 — an upgrade that cannot run must not break reads
        return _translated_copy(db_path)


def _translated_copy(db_path: Path) -> Optional[sqlite3.Connection]:
    try:
        src = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)
    except sqlite3.Error:
        return None
    try:
        cur = src.execute("SELECT * FROM overrides")
        names = [d[0] for d in cur.description]
        rows = cur.fetchall()
    except sqlite3.Error:
        return None
    finally:
        src.close()
    mem = sqlite3.connect(":memory:")
    mem.row_factory = sqlite3.Row
    mem.executescript(_SCHEMA)
    keep = [c for c in _COLUMNS if c in names]
    marks = ",".join("?" * len(keep))
    for row in rows:
        rec = dict(zip(names, row))
        new_id = legacy_ids.translate_rule_id(str(rec["rule_id"]))
        if new_id is None:
            continue
        rec["rule_id"] = new_id
        mem.execute(f"INSERT INTO overrides ({', '.join(keep)}) VALUES ({marks})",
                    [rec[c] for c in keep])
    mem.commit()
    return mem


def _now(now: Optional[str]) -> str:
    return now if now is not None else datetime.now(timezone.utc).isoformat()


MAX_NOTE, MAX_FINDING_KEY, MAX_COURSE_CODE = 500, 200, 80


class OverrideCapacityError(ValueError): ...


def set_override(academic_year: str, course_code: str, rule_id: str,
                 finding_key: str, active: bool = True, *,
                 note: Optional[str] = None,
                 source_user: Optional[dict] = None,
                 actor: Optional[str] = None,
                 actor_method: Optional[str] = None,
                 now: Optional[str] = None,
                 db_path: Optional[Path] = None) -> None:
    for label, value, cap in (("note", note, MAX_NOTE), ("finding_key", finding_key, MAX_FINDING_KEY),
                              ("course_code", course_code, MAX_COURSE_CODE)):
        if value is not None and len(str(value)) > cap:
            raise ValueError(f"{label} is too long (at most {cap} characters)")
    db_path = Path(db_path or config.OVERRIDES_DB)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    ts = _now(now)
    source_user_json = None if source_user is None else json.dumps(
        source_user, ensure_ascii=False)
    con = _connect(db_path)
    try:
        ensure_schema(con)
        cap = config.MAX_OVERRIDE_ROWS
        if cap > 0:
            con.commit()
            con.execute("BEGIN IMMEDIATE")
            key = (academic_year, course_code, rule_id, finding_key)
            known = con.execute(
                "SELECT 1 FROM overrides WHERE academic_year = ? AND "
                "course_code = ? AND rule_id = ? AND finding_key = ?",
                key).fetchone()
            if not known and con.execute(
                    "SELECT COUNT(*) FROM overrides").fetchone()[0] >= cap:
                con.rollback()
                raise OverrideCapacityError(
                    f"The acknowledgement store is full ({cap} entries); new "
                    "acknowledgements are refused until the limit "
                    "(CURRICULOOM_MAX_OVERRIDE_ROWS) is raised. Existing ones "
                    "can still be changed.")
        con.execute(
            "INSERT INTO overrides "
            "(academic_year, course_code, rule_id, finding_key, active, "
            " created_at, updated_at, note, source_user_json, "
            " actor, actor_method) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(academic_year, course_code, rule_id, finding_key) "
            "DO UPDATE SET "
            "  active          = excluded.active, "
            "  updated_at      = excluded.updated_at, "
            "  note            = COALESCE(excluded.note, overrides.note), "
            "  source_user_json = excluded.source_user_json, "
            "  actor           = excluded.actor, "
            "  actor_method    = excluded.actor_method",
            (academic_year, course_code, rule_id, finding_key,
             int(bool(active)), ts, ts, note, source_user_json,
             actor or "", actor_method or ""))
        con.commit()
    finally:
        con.close()


def _read(sql: str, params: tuple,
          db_path: Optional[Path]) -> list[dict]:
    db_path = Path(db_path or config.OVERRIDES_DB)
    if not db_path.exists():
        return []
    con = _open_read(db_path)
    if con is None:
        return []
    try:
        return [dict(r) for r in con.execute(sql, params).fetchall()]
    except sqlite3.DatabaseError:
        return []
    finally:
        con.close()


def get_override(academic_year: str, course_code: str, rule_id: str,
                 finding_key: str,
                 db_path: Optional[Path] = None) -> Optional[dict]:
    rows = _read(
        "SELECT * FROM overrides WHERE academic_year = ? AND course_code = ? "
        "AND rule_id = ? AND finding_key = ?",
        (academic_year, course_code, rule_id, finding_key), db_path)
    return rows[0] if rows else None


def is_excluded(academic_year: str, course_code: str, rule_id: str,
                finding_key: str, db_path: Optional[Path] = None) -> bool:
    row = get_override(academic_year, course_code, rule_id, finding_key,
                       db_path=db_path)
    return bool(row and row["active"])


def overrides_for(academic_year: str, course_code: str,
                  db_path: Optional[Path] = None, *,
                  any_case: bool = False) -> dict:
    if not any_case:
        rows = _read(
            "SELECT * FROM overrides WHERE academic_year = ? AND course_code = ?",
            (academic_year, course_code), db_path)
        return {(r["rule_id"], r["finding_key"]): r for r in rows}
    wanted = str(course_code).strip()
    rows = _read(
        "SELECT * FROM overrides WHERE academic_year = ? "
        "AND TRIM(course_code) = ? COLLATE NOCASE",
        (academic_year, wanted), db_path)
    out: dict = {}
    for r in sorted(rows, key=lambda r: r["course_code"] == course_code):
        out[(r["rule_id"], r["finding_key"])] = r
    return out


def prev_academic_year(academic_year: str) -> Optional[str]:
    if not isinstance(academic_year, str):
        return None
    m = _AY_RE.match(academic_year)
    if not m:
        return None
    start, end = int(m.group(1)), int(m.group(2))
    if end != start + 1:
        return None
    return f"{start - 1}-{end - 1}"


def previous_year_excluded(academic_year: str, course_code: str, rule_id: str,
                           finding_key: str,
                           db_path: Optional[Path] = None) -> bool:
    prev = prev_academic_year(academic_year)
    if prev is None:
        return False
    return is_excluded(prev, course_code, rule_id, finding_key, db_path=db_path)
