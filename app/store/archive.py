from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from app import config, extensions


VOCABULARY = "en/3"


class UnsupportedVocabulary(RuntimeError): ...


class DumpInProgress(RuntimeError): ...


def _atomic_write_text(path: Path, text: str) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        with tmp.open("w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


DEMO_NOTICE = "Fictional demo data"


def is_demo_manifest(manifest: Optional[dict]) -> bool:
    source = (manifest or {}).get("source")
    return isinstance(source, dict) and source.get("kind") == "demo"


def _slug(text: str, max_len: int = 60) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
    return s[:max_len] or "x"


_PROGRAMME_ID_RE = re.compile(r"^[0-9]{1,12}$")


def audit(event: str, detail: Optional[dict] = None, source_user: Optional[dict] = None) -> dict:
    entry = {
        "ts": utcnow(),
        "event": event,
        "source_user": source_user or {},
        "detail": detail or {},
    }
    try:
        config.AUDIT_LOG.parent.mkdir(parents=True, exist_ok=True)
        with config.AUDIT_LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return entry


_TAIL_BLOCK = 64 * 1024


def _tail_lines(path: Path, limit: int) -> list[str]:
    if limit <= 0:
        return []
    blocks: list[bytes] = []
    newlines = 0
    with path.open("rb") as f:
        f.seek(0, os.SEEK_END)
        pos = f.tell()
        while pos > 0 and newlines <= limit:
            step = min(_TAIL_BLOCK, pos)
            pos -= step
            f.seek(pos)
            block = f.read(step)
            blocks.append(block)
            newlines += block.count(b"\n")
    lines = b"".join(reversed(blocks)).split(b"\n")
    if pos > 0:
        lines = lines[1:]
    return [line.decode("utf-8", errors="replace")
            for line in lines if line.strip()][-limit:]


def read_audit(limit: int = 200) -> list[dict]:
    try:
        lines = _tail_lines(config.AUDIT_LOG, limit)
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            out.append(extensions.normalise("audit", json.loads(line)))
        except json.JSONDecodeError:
            continue
    return list(reversed(out))


_READABLE: dict = {}
_SUPPORTED: dict = {}


class Dump:
    def __init__(self, path: Path):
        self.path = path
        self.raw_dir = path / "raw"

    @property
    def dump_id(self) -> str:
        return self.path.name

    @classmethod
    def create(cls, programme_id: str, label: str = "") -> "Dump":
        programme_id = str(programme_id)
        if not _PROGRAMME_ID_RE.match(programme_id):
            raise ValueError(
                f"Invalid programme id {programme_id!r}: expected a numeric source programme id "
                "of 1-12 digits (e.g. 1000).")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        base = f"{stamp}__programme-{programme_id}" + (f"__{_slug(label)}" if label else "")
        name = base
        attempt = 1
        config.DUMPS_DIR.mkdir(parents=True, exist_ok=True)
        while True:
            d = cls(config.DUMPS_DIR / name)
            try:
                d.path.mkdir(exist_ok=False)
                d.raw_dir.mkdir()
                return d
            except FileExistsError:
                attempt += 1
                if attempt > 99:
                    raise
                name = f"{base}-{attempt}"

    def write_raw(self, seq: int, slug: str, body: bytes) -> str:
        fname = f"{seq:03d}__{_slug(slug)}.json"
        path = self.raw_dir / fname
        if path.exists():
            raise FileExistsError(
                f"refusing to overwrite existing raw file {path.name} in "
                f"{self.dump_id}: raw responses are write-once (permanence).")
        path.write_bytes(body)
        return fname

    def write_manifest(self, manifest: dict) -> None:
        _atomic_write_text(self.path / "manifest.json",
                           json.dumps(manifest, indent=2, ensure_ascii=False))

    def manifest(self) -> dict:
        p = self.path / "manifest.json"
        if not p.exists():
            return {}
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise DumpInProgress(
                f"snapshot {self.dump_id} is still being written "
                "(its manifest.json is incomplete)") from exc
        return extensions.normalise("manifest", raw)

    def is_demo(self) -> bool:
        try:
            return is_demo_manifest(self.manifest())
        except DumpInProgress:
            return False

    def in_progress(self) -> bool:
        p = self.path / "manifest.json"
        try:
            st = p.stat()
        except OSError:
            return True
        key = (str(p), st.st_mtime_ns, st.st_size)
        hit = _READABLE.get(key)
        if hit is None:
            try:
                json.loads(p.read_text(encoding="utf-8"))
                hit = True
            except (json.JSONDecodeError, OSError):
                hit = False
            if hit:
                _READABLE[key] = True
        return not hit

    def model_state(self) -> str:
        p = self.path / "model.json"
        try:
            st = p.stat()
        except OSError:
            return "ok"
        key = (str(p), st.st_mtime_ns, st.st_size)
        hit = _SUPPORTED.get(key)
        if hit is None:
            try:
                self.model()
                hit = "ok"
            except UnsupportedVocabulary:
                hit = "unsupported"
            except DumpInProgress:
                hit = "unreadable"
            _SUPPORTED[key] = hit
        return hit

    def supported(self) -> bool:
        return self.model_state() == "ok"

    def model(self) -> dict:
        p = self.path / "model.json"
        if not p.exists():
            return {}
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise DumpInProgress(
                f"snapshot {self.dump_id} is still being written "
                "(its model.json is incomplete)") from exc
        model = extensions.normalise("model", raw)
        if model and model.get("vocabulary") != VOCABULARY:
            raise UnsupportedVocabulary(
                f"snapshot {self.dump_id}: snapshot format version "
                f"{model.get('vocabulary') or 'unknown'} is not supported by this installation")
        return model

    def validation(self) -> dict:
        p = self.path / "validation.json"
        if not p.exists():
            return {}
        from app.validation import legacy_ids, selection
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
        raw = legacy_ids.translate_report(raw)
        return selection.apply(extensions.normalise("validation", raw))

    def write_model(self, model: dict) -> None:
        _atomic_write_text(self.path / "model.json",
                           json.dumps(model, indent=2, ensure_ascii=False))

    def write_validation(self, results: dict) -> None:
        _atomic_write_text(self.path / "validation.json",
                           json.dumps(results, indent=2, ensure_ascii=False))

    def raw_docs(self) -> list[tuple[str, dict]]:
        out = []
        for f in sorted(self.raw_dir.glob("*.json")):
            try:
                out.append((f.name, json.loads(f.read_text(encoding="utf-8"))))
            except (json.JSONDecodeError, OSError):
                continue
        return out


def list_dumps(include_in_progress: bool = False) -> list[Dump]:
    if not config.DUMPS_DIR.exists():
        return []
    dumps = [Dump(p) for p in sorted(config.DUMPS_DIR.iterdir(), reverse=True)
             if p.is_dir()]
    return dumps if include_in_progress else [d for d in dumps if not d.in_progress()]


def get_dump(dump_id: str) -> Optional[Dump]:
    if not dump_id or "/" in dump_id or ".." in dump_id or "\0" in dump_id:
        return None
    p = config.DUMPS_DIR / dump_id
    if p.name != dump_id or p.parent != config.DUMPS_DIR:
        return None
    try:
        if not p.is_dir():
            return None
    except (OSError, ValueError):
        return None
    return Dump(p)
