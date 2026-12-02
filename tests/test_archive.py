from __future__ import annotations

from datetime import datetime

import pytest

from app import config
from app.store import archive
from app.store.archive import Dump


@pytest.mark.parametrize("bad", [
    "../../../etc/passwd",
    "",
    "abcdef",
    "1000; rm -rf /",
    "1234567890123",
    "10 99",
    "-1",
])
def test_create_rejects_non_numeric_programme_ids(tmp_data, bad):
    with pytest.raises(ValueError, match="Invalid programme id"):
        Dump.create(bad)
    assert not config.DUMPS_DIR.exists() or not any(config.DUMPS_DIR.iterdir())


def test_create_accepts_numeric_id_and_slugs_label(tmp_data):
    d = Dump.create("1000", label="DS 26/27!")
    assert d.path.parent == config.DUMPS_DIR
    assert d.raw_dir.is_dir()
    assert d.dump_id.endswith("__programme-1000__ds-26-27")


def test_create_same_second_collision_gets_suffix(tmp_data, monkeypatch):
    class _FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 9, 14, 12, 0, 0, tzinfo=tz)

    monkeypatch.setattr(archive, "datetime", _FrozenDatetime)
    ids = [Dump.create("100", label="x").dump_id for _ in range(3)]
    assert ids == ["20260914T120000Z__programme-100__x",
                   "20260914T120000Z__programme-100__x-2",
                   "20260914T120000Z__programme-100__x-3"]
    for dump_id in ids:
        assert (config.DUMPS_DIR / dump_id / "raw").is_dir()


def test_write_raw_refuses_to_overwrite_existing_evidence(tmp_data):
    d = Dump.create("100", label="x")
    d.write_raw(1, "node-100", b'{"data": [1]}')
    with pytest.raises(FileExistsError, match="write-once"):
        d.write_raw(1, "node-100", b'{"data": [2]}')
    assert (d.raw_dir / "001__node-100.json").read_bytes() == b'{"data": [1]}'


def test_archive_exposes_no_delete_or_prune_api():
    banned = ("delete", "remove", "prune", "rotate", "purge", "unlink", "rmtree")
    for name in dir(archive):
        assert not any(b in name.lower() for b in banned), f"archive.{name}"
    for name in dir(Dump):
        assert not any(b in name.lower() for b in banned), f"Dump.{name}"


def test_create_never_lands_in_an_existing_folder_without_raw(tmp_data, monkeypatch):
    class _Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 9, 14, 12, 0, 0, tzinfo=tz)

    monkeypatch.setattr(archive, "datetime", _Frozen)
    restored = config.DUMPS_DIR / "20260914T120000Z__programme-100"
    restored.mkdir(parents=True)
    (restored / "model.json").write_text("{}", encoding="utf-8")
    new = archive.Dump.create("100")
    assert new.dump_id == "20260914T120000Z__programme-100-2"
    assert (restored / "model.json").read_text(encoding="utf-8") == "{}"
    assert not (restored / "raw").exists()


def test_read_audit_takes_the_newest_events_from_the_end_of_the_log(tmp_data):
    for n in range(400):
        archive.audit("note", {"n": n, "pad": "x" * 400})
    assert config.AUDIT_LOG.stat().st_size > 2 * archive._TAIL_BLOCK
    assert [e["detail"]["n"] for e in archive.read_audit(limit=8)] == list(range(399, 391, -1))
    everything = archive.read_audit(limit=10_000)
    assert [e["detail"]["n"] for e in everything] == list(range(399, -1, -1))
    assert archive.read_audit(limit=0) == []

