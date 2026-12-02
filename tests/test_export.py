from __future__ import annotations

import io
import zipfile

from app.store import archive, export
from builders import ModelBuilder
from conftest import write_dump

SNAP_A = "20260101T000000Z__programme-100__a"
SNAP_B = "20260201T000000Z__programme-100__b"


def _model() -> dict:
    b = ModelBuilder()
    b.course("201", "Course Alpha", course_code="DEMO-01")
    return b.build()


def _seed_two_dumps() -> None:
    a = write_dump(SNAP_A, model=_model())
    a.write_raw(1, "node-100", b'{"data": []}')
    write_dump(SNAP_B, model=_model())


def _names(content: bytes) -> list[str]:
    return zipfile.ZipFile(io.BytesIO(content)).namelist()


def test_dump_zip_contains_derived_and_raw_files(tmp_data):
    _seed_two_dumps()
    dump = archive.get_dump(SNAP_A)
    names = _names(export.dump_zip_bytes(dump))
    assert f"{SNAP_A}/manifest.json" in names
    assert f"{SNAP_A}/model.json" in names
    assert f"{SNAP_A}/raw/001__node-100.json" in names
    assert all(n.startswith(f"{SNAP_A}/") for n in names)


def test_archive_zip_contains_every_dump(tmp_data):
    _seed_two_dumps()
    buf = io.BytesIO()
    n_dumps, n_files = export.write_archive_zip(buf)
    assert n_dumps == 2 and n_files >= 4
    names = _names(buf.getvalue())
    assert any(n.startswith(f"{SNAP_A}/") for n in names)
    assert any(n.startswith(f"{SNAP_B}/") for n in names)


def test_export_does_not_mutate_the_archive(tmp_data):
    from app import config
    _seed_two_dumps()
    before = sorted(p.name for p in config.DUMPS_DIR.iterdir())
    export.archive_zip_bytes()
    export.dump_zip_bytes(archive.get_dump(SNAP_A))
    assert len(archive.list_dumps()) == 2
    assert sorted(p.name for p in config.DUMPS_DIR.iterdir()) == before


def test_http_export_routes_stream_valid_complete_zips(tmp_data):
    from fastapi.testclient import TestClient

    from app.main import app

    _seed_two_dumps()
    client = TestClient(app)

    r = client.get("/dumps/export.zip")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/zip"
    assert int(r.headers["content-length"]) == len(r.content)
    assert set(_names(r.content)) == set(_names(export.archive_zip_bytes()))

    one = client.get(f"/dumps/{SNAP_A}/export.zip")
    assert one.status_code == 200
    assert int(one.headers["content-length"]) == len(one.content)
    names = _names(one.content)
    assert f"{SNAP_A}/manifest.json" in names
    assert all(n.startswith(f"{SNAP_A}/") for n in names)


def test_a_second_whole_archive_export_is_refused_while_one_runs(tmp_data):
    from fastapi.testclient import TestClient

    from app.web.routes import snapshots
    from app.main import app

    _seed_two_dumps()
    client = TestClient(app)
    assert snapshots._acquire_export_slot()
    try:
        r = client.get("/dumps/export.zip")
        assert r.status_code == 429
        assert "already running" in r.text and r.headers["retry-after"]
        assert client.get(f"/dumps/{SNAP_A}/export.zip").status_code == 200
    finally:
        snapshots._exports_running = 0
    assert client.get("/dumps/export.zip").status_code == 200


def test_export_slot_is_freed_after_a_finished_stream_and_a_failed_build(
        tmp_data, monkeypatch):
    from fastapi.testclient import TestClient

    from app.web.routes import snapshots
    from app.main import app
    from app.store import export as store_export

    _seed_two_dumps()
    client = TestClient(app, raise_server_exceptions=False)
    for _ in range(3):
        assert client.get("/dumps/export.zip").status_code == 200
    assert snapshots._exports_running == 0

    def boom(fileobj):
        raise RuntimeError("disk full")

    real = store_export.write_archive_zip
    monkeypatch.setattr(store_export, "write_archive_zip", boom)
    assert client.get("/dumps/export.zip").status_code == 500
    assert snapshots._exports_running == 0
    monkeypatch.setattr(store_export, "write_archive_zip", real)
    assert client.get("/dumps/export.zip").status_code == 200


def test_the_export_cap_is_configurable(tmp_data, monkeypatch):
    from app import config
    from app.web.routes import snapshots

    monkeypatch.setattr(config, "MAX_CONCURRENT_EXPORTS", 2)
    assert snapshots._acquire_export_slot() and snapshots._acquire_export_slot()
    assert not snapshots._acquire_export_slot()
    snapshots._exports_running = 0


def test_an_abandoned_stream_frees_its_slot(tmp_data):
    import gc

    from app.web.routes import snapshots

    assert snapshots._acquire_export_slot()
    resp = snapshots._zip_stream_response(lambda f: f.write(b"x"), "x.zip",
                                     on_done=snapshots._export_slot_releaser())
    assert snapshots._exports_running == 1
    del resp
    gc.collect()
    assert snapshots._exports_running == 0


def test_export_does_not_follow_a_link_out_of_the_snapshot_folder(tmp_data, tmp_path):
    import io
    import zipfile

    from app.store import export
    from conftest import small_model_dict, write_dump
    dump = write_dump("20260101T000000Z__programme-100__a", small_model_dict())
    outside = tmp_path / "outside.txt"
    outside.write_text("not part of the snapshot")
    (dump.path / "notes.txt").symlink_to(outside)
    buf = io.BytesIO()
    export.write_dump_zip(dump, buf)
    names = zipfile.ZipFile(buf).namelist()
    assert not any(n.endswith("notes.txt") for n in names)
    assert any(n.endswith("model.json") for n in names)
