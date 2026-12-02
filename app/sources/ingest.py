from __future__ import annotations

import hashlib
import json
import re
import threading
from datetime import datetime, timedelta, timezone

from app import config
from app.sources.base import Snapshot
from app.store import archive

_store_lock = threading.Lock()
_STAMP_RE = re.compile(r"^(\d{8}T\d{6}Z)__")
_VOLATILE_MODEL_KEYS = frozenset({"built_at", "dump_id"})


class DuplicateSnapshot(ValueError):
    def __init__(self, dump_id: str):
        self.dump_id = dump_id
        super().__init__(f"No change since {dump_id}: the content is identical to "
                         "the latest snapshot of this programme, academic year and "
                         "scope, so nothing was stored.")


class UnsupportedModel(ValueError): ...


class SnapshotRateLimited(RuntimeError): ...


def content_hash(model: dict) -> str:
    model = json.loads(json.dumps(model or {}, ensure_ascii=False))
    body = {k: v for k, v in model.items() if k not in _VOLATILE_MODEL_KEYS}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def _identity(man: dict) -> tuple[str, str, str, str]:
    prog = man.get("programme") or {}
    scope = man.get("scope") if isinstance(man.get("scope"), dict) else {}
    return (str(prog.get("id") or man.get("programme_id") or ""),
            str(man.get("academic_year") or ""),
            str(scope.get("semester") or ""),
            str(scope.get("block") or ""))


def latest_matching(man: dict):
    want = _identity(man)
    for dump in archive.list_dumps():
        try:
            if _identity(dump.manifest() or {}) == want:
                return dump
        except archive.DumpInProgress:
            continue
    return None


def _stored_hash(dump: archive.Dump) -> str:
    try:
        return content_hash(json.loads((dump.path / "model.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return ""


def recent_snapshot_count(window: timedelta = timedelta(hours=1)) -> int:
    if not config.DUMPS_DIR.exists():
        return 0
    cutoff = datetime.now(timezone.utc) - window
    n = 0
    for p in config.DUMPS_DIR.iterdir():
        m = _STAMP_RE.match(p.name)
        if not m:
            continue
        try:
            made = datetime.strptime(m.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if made >= cutoff:
            n += 1
    return n


def check_rate() -> None:
    cap = config.MAX_SNAPSHOTS_PER_HOUR
    if cap > 0 and recent_snapshot_count() >= cap:
        raise SnapshotRateLimited(
            f"The limit of {cap} new snapshots per hour is reached; snapshots are "
            "permanent, so creation is capped. Try again later.")


def store_snapshot(snapshot: Snapshot, *, force: bool = False) -> archive.Dump:
    tag = (snapshot.model or {}).get("vocabulary")
    if tag != archive.VOCABULARY:
        raise UnsupportedModel(
            f"The model's vocabulary is {tag or 'not stated'}; this "
            f"installation stores {archive.VOCABULARY} only (a source sets "
            "`vocabulary` on the model it returns).")
    with _store_lock:
        check_rate()
        man = dict(snapshot.manifest)
        if not force:
            last = latest_matching(man)
            if last is not None and _stored_hash(last) == content_hash(snapshot.model):
                raise DuplicateSnapshot(last.dump_id)
        return _store(snapshot)


def _store(snapshot: Snapshot) -> archive.Dump:
    man = dict(snapshot.manifest)
    model = dict(snapshot.model)
    prog = man.get("programme") or {}
    programme_id = str(prog.get("id") or man.get("programme_id") or "")
    now = archive.utcnow()
    dump = archive.Dump.create(programme_id, str(man.get("label") or ""))
    man.update({
        "schema_version": man.get("schema_version", 1),
        "vocabulary": archive.VOCABULARY,
        "dump_id": dump.dump_id,
        "programme_id": programme_id,
        "status": "complete",
        "started_at": man.get("started_at") or now,
        "finished_at": man.get("finished_at") or now,
        "captured_at": man.get("captured_at") or now,
        "programme": {"id": programme_id, "name": prog.get("name", "")},
        "curricula": man.get("curricula") or [],
        "counts": man.get("counts") or {},
        "requests": [],
        "errors": [],
        "label": man.get("label", ""),
        "source": man.get("source") or {"kind": "unknown"},
        "scope": man.get("scope") or {"semester": "", "block": ""},
    })
    model["dump_id"] = dump.dump_id
    dump.write_model(model)
    dump.write_manifest(man)
    archive.audit("snapshot_stored", {
        "dump_id": dump.dump_id, "programme_id": programme_id,
        "source": man["source"].get("kind"),
        "academic_year": man.get("academic_year", "")},
        source_user=man.get("source_user") if isinstance(
            man.get("source_user"), dict) else None)
    return dump
