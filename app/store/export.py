from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from typing import BinaryIO, Iterable

from app import extensions
from app.store import archive
from app.store.archive import Dump


DEMO_NOTICE_KEY = "data_notice"


def _export_manifest(path: Path) -> bytes:
    raw = path.read_bytes()
    try:
        man = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return raw
    if not isinstance(man, dict):
        return raw
    man = extensions.normalise("manifest", man)
    if archive.is_demo_manifest(man):
        man[DEMO_NOTICE_KEY] = archive.DEMO_NOTICE
    return json.dumps(man, indent=2, ensure_ascii=False).encode("utf-8")


def _readable_model(dump: Dump) -> bool:
    try:
        return bool(dump.model())
    except (archive.DumpInProgress, archive.UnsupportedVocabulary):
        return False


def _add_dump(zf: zipfile.ZipFile, dump: Dump) -> int:
    base = dump.path
    n = 0
    for p in sorted(base.rglob("*")):
        if p.is_file() and not p.is_symlink():
            rel = p.relative_to(base)
            arcname = str(Path(dump.dump_id) / rel)
            if rel.as_posix() == "manifest.json":
                zf.writestr(arcname, _export_manifest(p))
            elif rel.as_posix() == "model.json" and _readable_model(dump):
                zf.writestr(arcname, json.dumps(dump.model(), indent=2,
                                                ensure_ascii=False))
            elif rel.as_posix() == "validation.json":
                zf.writestr(arcname, json.dumps(dump.validation(), indent=2,
                                                ensure_ascii=False))
            else:
                zf.write(p, arcname=arcname)
            n += 1
    return n


def write_dump_zip(dump: Dump, fileobj: BinaryIO) -> int:
    with zipfile.ZipFile(fileobj, "w", zipfile.ZIP_DEFLATED) as zf:
        return _add_dump(zf, dump)


def dump_zip_bytes(dump: Dump) -> bytes:
    buf = io.BytesIO()
    write_dump_zip(dump, buf)
    return buf.getvalue()


def write_archive_zip(fileobj: BinaryIO,
                      dumps: Iterable[Dump] | None = None) -> tuple[int, int]:
    if dumps is None:
        dumps = archive.list_dumps()
    n_dumps = n_files = 0
    with zipfile.ZipFile(fileobj, "w", zipfile.ZIP_DEFLATED) as zf:
        for dump in dumps:
            n_files += _add_dump(zf, dump)
            n_dumps += 1
    return n_dumps, n_files


def archive_zip_bytes() -> bytes:
    buf = io.BytesIO()
    write_archive_zip(buf)
    return buf.getvalue()
