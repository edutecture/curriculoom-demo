from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Optional

from app import config
from app.store import archive
from app.validation.context import ModelContext

_SCHEMA = """
CREATE TABLE dumps (
    dump_id          TEXT PRIMARY KEY,
    started_at       TEXT,
    finished_at      TEXT,
    status           TEXT,
    programme_id     TEXT,
    label            TEXT,
    programme_name   TEXT,
    source_user_name  TEXT,
    source_user_email TEXT,
    counts_json      TEXT
);
CREATE TABLE records (
    dump_id       TEXT,
    record_id     TEXT,
    name          TEXT,
    kind          TEXT,
    parent        TEXT,
    year          TEXT,
    semester      TEXT,
    block         TEXT,
    archived      INTEGER,
    visible       INTEGER,
    curriculum_ref TEXT,
    PRIMARY KEY (dump_id, record_id)
);
CREATE TABLE fields (
    dump_id       TEXT,
    record_id     TEXT,
    field_key     TEXT,
    name          TEXT,
    type          TEXT,
    value_json    TEXT,
    labels_json   TEXT,
    field_id      TEXT
);
CREATE TABLE field_catalogue (
    dump_id       TEXT,
    field_id      TEXT,
    name          TEXT,
    field_key     TEXT,
    type          TEXT,
    required      INTEGER,
    tooltip       TEXT,
    common_name   TEXT
);
CREATE TABLE goals (
    dump_id               TEXT,
    goal_id               TEXT,
    abbreviation          TEXT,
    description           TEXT,
    curriculum_ref         TEXT,
    ilo_ids_json          TEXT,
    referenced_by_ids_json TEXT
);
CREATE TABLE ilos (
    dump_id      TEXT,
    ilo_id       TEXT,
    abbreviation TEXT,
    description  TEXT
);
CREATE TABLE validations (
    dump_id      TEXT,
    run_at       TEXT,
    worst        TEXT,
    summary_json TEXT
);
CREATE TABLE findings (
    dump_id       TEXT,
    run_at        TEXT,
    rule_id       TEXT,
    status        TEXT,
    scope         TEXT,
    scope_name    TEXT,
    message       TEXT,
    evidence_json TEXT
);
CREATE TABLE audit (
    ts              TEXT,
    event           TEXT,
    source_user_json TEXT,
    detail_json     TEXT
);
CREATE INDEX idx_findings_dump  ON findings (dump_id);
CREATE INDEX idx_findings_scope ON findings (scope, rule_id);
CREATE INDEX idx_fields_record  ON fields (dump_id, record_id);
"""

TABLES = ("dumps", "records", "fields", "field_catalogue", "goals", "ilos",
          "validations", "findings", "audit")

INDEX_VERSION = 4


def _json(value: Any) -> Optional[str]:
    return None if value is None else json.dumps(value, ensure_ascii=False)


def _flag(value: Any) -> Optional[int]:
    return None if value is None else int(bool(value))


def _connect(db_path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    return con


AUDIT_ROWS_MAX = 50_000

def rebuild(db_path: Optional[Path] = None) -> dict[str, int]:
    db_path = Path(db_path or config.INDEX_DB)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = _connect(db_path)
    try:
        cur = con.cursor()
        for (name,) in cur.execute(
                "SELECT name FROM sqlite_master WHERE type='table'").fetchall():
            if not name.startswith("sqlite_"):
                cur.execute(f'DROP TABLE IF EXISTS "{name}"')
        cur.executescript(_SCHEMA)
        for dump in archive.list_dumps():
            if not dump.supported():
                continue
            _index_dump(cur, dump)
        for entry in archive.read_audit(limit=AUDIT_ROWS_MAX):
            cur.execute(
                "INSERT INTO audit VALUES (?,?,?,?)",
                (entry.get("ts"), entry.get("event"), _json(entry.get("source_user") or {}),
                 _json(entry.get("detail") or {})))
        cur.execute(f"PRAGMA user_version = {INDEX_VERSION}")
        con.commit()
        return {t: cur.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                for t in TABLES}
    finally:
        con.close()


def _index_dump(cur: sqlite3.Cursor, dump: archive.Dump) -> None:
    manifest = dump.manifest()
    model = dump.model()
    user = manifest.get("source_user") or {}
    ctx = ModelContext(model)
    programme = manifest.get("programme") or ctx.programme()
    cur.execute(
        "INSERT OR REPLACE INTO dumps VALUES (?,?,?,?,?,?,?,?,?,?)",
        (dump.dump_id, manifest.get("started_at"), manifest.get("finished_at"),
         manifest.get("status"), manifest.get("programme_id"), manifest.get("label"),
         programme.get("name"), user.get("name"), user.get("email"),
         _json(manifest.get("counts"))))

    for record in ctx.records():
        record_id = record["id"]
        node = ctx.outline_row(record_id)
        cur.execute(
            "INSERT OR REPLACE INTO records VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (dump.dump_id, record_id, record.get("name"), ctx.kind_of(record, None),
             node.get("parent"), node.get("year"), node.get("semester"),
             node.get("block"), _flag(record.get("archived")),
             _flag(record.get("visible")), record.get("curriculum_ref")))
        for field_key, cell in (record.get("fields") or {}).items():
            cur.execute(
                "INSERT INTO fields VALUES (?,?,?,?,?,?,?,?)",
                (dump.dump_id, record_id, field_key, cell.get("name"),
                 cell.get("type"), _json(cell.get("value")),
                 _json(cell.get("labels")), ctx.cell_field_id(cell)))

    for def_id, defn in ctx.field_catalogue().items():
        cur.execute(
            "INSERT INTO field_catalogue VALUES (?,?,?,?,?,?,?,?)",
            (dump.dump_id, def_id, defn.get("name"),
             defn.get("field_key"), defn.get("type"),
             _flag(defn.get("required")), defn.get("tooltip"),
             defn.get("common_name")))

    for goal_id, goal in ctx.goals().items():
        if not isinstance(goal, dict):
            continue
        attrs = ctx.row_values(goal)
        cur.execute(
            "INSERT INTO goals VALUES (?,?,?,?,?,?,?)",
            (dump.dump_id, goal_id, attrs.get("abbreviation"),
             attrs.get("description_main") or attrs.get("description"),
             attrs.get("curriculum_ref"),
             _json(goal.get("ilo_ids") or []),
             _json(ctx.referenced_by_ids(goal))))

    for ilo_id, ilo in ctx.ilos().items():
        if not isinstance(ilo, dict):
            continue
        attrs = ctx.row_values(ilo)
        cur.execute(
            "INSERT INTO ilos VALUES (?,?,?,?)",
            (dump.dump_id, ilo_id, attrs.get("abbreviation"),
             attrs.get("description_main") or attrs.get("description")))

    validation = dump.validation()
    if validation:
        run_at = validation.get("run_at")
        summary = validation.get("summary") or {}
        cur.execute("INSERT INTO validations VALUES (?,?,?,?)",
                    (dump.dump_id, run_at, summary.get("worst"), _json(summary)))
        for rule in validation.get("rules") or []:
            for f in rule.get("findings") or []:
                cur.execute(
                    "INSERT INTO findings VALUES (?,?,?,?,?,?,?,?)",
                    (dump.dump_id, run_at, f.get("rule_id"), f.get("status"),
                     f.get("scope"), f.get("scope_name"), f.get("message"),
                     _json(f.get("evidence") or {})))


def _ensure_current(db_path: Path) -> bool:
    try:
        con = _connect(db_path)
        try:
            version = con.execute("PRAGMA user_version").fetchone()[0]
            ours = con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' "
                               "AND name = 'dumps'").fetchone() is not None
        finally:
            con.close()
    except sqlite3.DatabaseError:
        return False
    if version == INDEX_VERSION:
        return True
    if not ours:
        return False
    try:
        rebuild(db_path)
    except Exception:  # noqa: BLE001 — an unrebuildable stale index reads as empty
        return False
    return True


def _query(sql: str, params: tuple = (),
           db_path: Optional[Path] = None) -> list[dict]:
    db_path = Path(db_path or config.INDEX_DB)
    if not db_path.exists():
        return []
    if not _ensure_current(db_path):
        return []
    con = _connect(db_path)
    try:
        return [dict(r) for r in con.execute(sql, params).fetchall()]
    except sqlite3.OperationalError:
        return []
    finally:
        con.close()


def _decode(rows: list[dict]) -> list[dict]:
    for row in rows:
        for col in [c for c in row if c.endswith("_json")]:
            raw = row.pop(col)
            try:
                row[col[:-5]] = None if raw is None else json.loads(raw)
            except (json.JSONDecodeError, TypeError):
                row[col[:-5]] = raw
    return rows


def latest_dump_id(db_path: Optional[Path] = None) -> Optional[str]:
    rows = _query("SELECT dump_id FROM dumps "
                  "ORDER BY started_at DESC, dump_id DESC LIMIT 1",
                  db_path=db_path)
    return rows[0]["dump_id"] if rows else None


def dump_rows(db_path: Optional[Path] = None) -> list[dict]:
    return _decode(_query(
        "SELECT * FROM dumps ORDER BY started_at DESC, dump_id DESC",
        db_path=db_path))


def findings_for(dump_id: str, db_path: Optional[Path] = None) -> list[dict]:
    return _decode(_query(
        "SELECT * FROM findings WHERE dump_id = ? ORDER BY rule_id, scope",
        (dump_id,), db_path=db_path))


def finding_history(scope: Optional[str] = None, rule_id: Optional[str] = None,
                    db_path: Optional[Path] = None) -> list[dict]:
    sql = ("SELECT f.*, d.started_at, d.programme_name "
           "FROM findings f LEFT JOIN dumps d USING (dump_id) WHERE 1=1")
    params: list[str] = []
    if scope is not None:
        sql += " AND f.scope = ?"
        params.append(scope)
    if rule_id is not None:
        sql += " AND f.rule_id = ?"
        params.append(rule_id)
    sql += " ORDER BY d.started_at, f.dump_id, f.rule_id, f.scope"
    return _decode(_query(sql, tuple(params), db_path=db_path))


def counts_by_status(dump_id: str,
                     db_path: Optional[Path] = None) -> dict[str, int]:
    rows = _query("SELECT status, COUNT(*) AS n FROM findings "
                  "WHERE dump_id = ? GROUP BY status", (dump_id,),
                  db_path=db_path)
    return {r["status"]: r["n"] for r in rows}
