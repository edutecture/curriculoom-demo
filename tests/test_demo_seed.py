from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import config
from app.demo import seed
from app.sources.base import SnapshotRequest
from app.sources.demo import DemoSource
from app.sources.ingest import store_snapshot
from app.store import archive

PROGRAMMES = {"Master in Applied Demo Studies", "Bachelor in Demo Sciences"}


@pytest.fixture
def demo(tmp_data, monkeypatch):
    monkeypatch.setattr(config, "SOURCE_MODE", "demo")
    monkeypatch.setattr(config, "DEMO_SEED", True)
    return tmp_data


def _pairs() -> set[tuple[str, str]]:
    return {(d.manifest()["programme"]["id"], d.manifest()["academic_year"])
            for d in archive.list_dumps()}


def test_an_empty_volume_gets_every_shipped_capture(demo):
    stored = seed.seed_archive()
    assert len(stored) == 4
    assert _pairs() == {(p, y) for p in ("1000", "2000")
                        for y in ("2025-2026", "2026-2027")}
    assert all(d.validation() for d in archive.list_dumps())
    assert (demo / seed.SEED_MARKER).read_text().strip() == seed.demo_data_version()
    assert config.INDEX_DB.is_file()


def test_a_second_start_changes_nothing(demo):
    seed.seed_archive()
    before = sorted(d.dump_id for d in archive.list_dumps())
    assert seed.seed_archive() == []
    assert sorted(d.dump_id for d in archive.list_dumps()) == before


def test_an_older_volume_gains_only_what_it_lacks_and_keeps_everything(demo):
    old = [store_snapshot(DemoSource().fetch(SnapshotRequest("1000", y, "final")))
           for y in ("2025-2026", "2026-2027")]
    (demo / seed.SEED_MARKER).write_text("an-older-version\n")
    stored = seed.seed_archive()
    assert {archive.Dump(config.DUMPS_DIR / i).manifest()["programme"]["id"]
            for i in stored} == {"2000"}
    ids = {d.dump_id for d in archive.list_dumps()}
    assert {d.dump_id for d in old} <= ids and len(ids) == 4
    assert (demo / seed.SEED_MARKER).read_text().strip() == seed.demo_data_version()


def test_the_hourly_cap_pauses_seeding_and_the_next_start_finishes(demo, monkeypatch):
    monkeypatch.setattr(config, "MAX_SNAPSHOTS_PER_HOUR", 3)
    assert len(seed.seed_archive()) == 3
    assert not (demo / seed.SEED_MARKER).exists()
    monkeypatch.setattr(config, "MAX_SNAPSHOTS_PER_HOUR", 0)
    assert len(seed.seed_archive()) == 1
    assert len(_pairs()) == 4 and (demo / seed.SEED_MARKER).exists()


@pytest.mark.parametrize("mode,enabled", [("api", True), ("demo", False)])
def test_nothing_happens_outside_demo_mode_or_when_turned_off(tmp_data, monkeypatch,
                                                              mode, enabled):
    monkeypatch.setattr(config, "SOURCE_MODE", mode)
    monkeypatch.setattr(config, "DEMO_SEED", enabled)
    assert seed.seed_archive() == []
    assert archive.list_dumps() == [] and not (tmp_data / seed.SEED_MARKER).exists()


def test_a_seeding_failure_never_stops_the_server(demo, monkeypatch):
    def boom():
        raise OSError("read-only file system")
    monkeypatch.setattr(seed, "_seed", boom)
    assert seed.seed_archive() == []


def test_server_start_seeds_and_both_programmes_show(demo):
    from app.main import app
    with TestClient(app) as client:
        dumps = client.get("/dumps")
        home = client.get("/")
    assert dumps.status_code == 200 and home.status_code == 200
    assert all(name in dumps.text for name in PROGRAMMES)
    assert all(name in home.text for name in PROGRAMMES)
