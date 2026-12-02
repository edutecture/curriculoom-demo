from __future__ import annotations

import hashlib
import logging
import os

from app import config
from app.sources.base import SnapshotRequest
from app.sources.demo import TEMPLATES_DIR, DemoSource
from app.sources.ingest import (DuplicateSnapshot, SnapshotRateLimited,
                                store_snapshot)
from app.store import archive

SEED_MARKER = ".demo-seed"

_log = logging.getLogger("curriculoom")


def demo_data_version() -> str:
    h = hashlib.sha256()
    if TEMPLATES_DIR.is_dir():
        for p in sorted(TEMPLATES_DIR.rglob("*")):
            if p.is_file():
                h.update(p.relative_to(TEMPLATES_DIR).as_posix().encode("utf-8") + b"\0")
                h.update(p.read_bytes() + b"\0")
    return h.hexdigest()[:16]


def _recorded_version() -> str:
    try:
        return (config.DATA_DIR / SEED_MARKER).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _record_version(version: str) -> None:
    marker = config.DATA_DIR / SEED_MARKER
    marker.parent.mkdir(parents=True, exist_ok=True)
    tmp = marker.with_name(marker.name + ".tmp")
    tmp.write_text(version + "\n", encoding="utf-8")
    os.replace(tmp, marker)


def seed_archive() -> list[str]:
    if config.SOURCE_MODE != "demo" or not config.DEMO_SEED:
        return []
    try:
        return _seed()
    except Exception as exc:  # noqa: BLE001 - seeding must never stop the server
        _log.warning("demo seed skipped: %s", exc)
        return []


def _seed() -> list[str]:
    version = demo_data_version()
    if _recorded_version() == version:
        return []
    source = DemoSource()
    stored: list[str] = []
    finished = True
    for prog in source.list_programmes():
        for academic_year, capture in prog.captures:
            request = SnapshotRequest(programme_id=prog.programme_id,
                                      academic_year=academic_year, label=capture)
            try:
                dump = store_snapshot(source.fetch(request))
            except DuplicateSnapshot:
                continue
            except SnapshotRateLimited as exc:
                _log.warning("demo seed paused: %s", exc)
                finished = False
                break
            stored.append(dump.dump_id)
            try:
                from app.validation.engine import run_validation
                dump.write_validation(run_validation(dump))
            except Exception as exc:  # noqa: BLE001 - a report can be re-run from the UI
                _log.warning("demo seed: validating %s failed: %s", dump.dump_id, exc)
        if not finished:
            break
    if stored:
        try:
            from app.store.index import rebuild
            rebuild()
        except Exception as exc:  # noqa: BLE001 - the index is derived data
            _log.warning("demo seed: index rebuild skipped: %s", exc)
        archive.audit("demo_seeded", {"version": version, "dump_ids": stored})
    if finished:
        _record_version(version)
    return stored
