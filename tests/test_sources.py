from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from app import cli, config
from app.sources import registry
from app.sources.api import ApiSource
from app.sources.base import Snapshot, SnapshotRequest, SourceNotConfigured
from app.sources.demo import DemoSource
from app.sources.ingest import store_snapshot
from app.store import archive
from app.validation.engine import run_validation


@pytest.fixture
def client(tmp_data):
    from app.main import app
    return TestClient(app, follow_redirects=False)


@pytest.fixture
def demo_mode(monkeypatch):
    monkeypatch.setattr(config, "SOURCE_MODE", "demo")


def _store(force=False, **kw):
    req = SnapshotRequest(programme_id="1000", **kw)
    return store_snapshot(DemoSource().fetch(req), force=force)


def test_api_source_not_configured(monkeypatch):
    monkeypatch.setenv("CURRICULOOM_SOURCE_API_URL", "http://example.invalid")
    monkeypatch.setenv("CURRICULOOM_SOURCE_API_TOKEN", "x")
    src = ApiSource()
    st = src.status()
    assert (st.kind, st.state) == ("api", "not_configured")
    assert st.detail == "integration not implemented"
    with pytest.raises(SourceNotConfigured):
        src.list_programmes()
    with pytest.raises(SourceNotConfigured):
        src.fetch(SnapshotRequest(programme_id="1000"))


def test_api_source_ignores_output_api_token(monkeypatch):
    for name in ("CURRICULOOM_SOURCE_API_URL", "CURRICULOOM_SOURCE_API_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("CURRICULOOM_API_URL", "http://example.invalid")
    monkeypatch.setenv("CURRICULOOM_API_TOKEN", "output-api-token")
    st = ApiSource().status()
    assert st.state == "not_configured"
    assert st.detail != "integration not implemented"
    assert "output-api-token" not in st.detail


def test_api_mode_create_makes_nothing(client, monkeypatch):
    monkeypatch.setattr(config, "SOURCE_MODE", "api")
    r = client.post("/snapshot/create", data={"programme_id": "1000"})
    assert r.status_code == 303 and r.headers["location"].startswith("/snapshot/new")
    assert archive.list_dumps() == []
    page = client.get("/snapshot/new")
    assert "not configured" in page.text
    assert "Create demo snapshot" not in page.text


def test_demo_mode_creates_valid_dump(client, demo_mode):
    r = client.post("/snapshot/create",
                    data={"programme_id": "1000", "academic_year": "2025-2026", "label": "final"})
    assert r.status_code == 303 and r.headers["location"].startswith("/jobs/")
    job_id = r.headers["location"].split("/")[-1]
    from app.ui import jobs
    for _ in range(100):
        if jobs.get(job_id).status != "running":
            break
        time.sleep(0.05)
    assert jobs.get(job_id).status == "done", jobs.get(job_id).error
    dumps = archive.list_dumps()
    assert len(dumps) == 1
    assert dumps[0].manifest()["academic_year"] == "2025-2026"
    assert dumps[0].manifest()["label"] == "final"
    assert run_validation(dumps[0])["summary"]


def test_invalid_input_creates_no_job(client, demo_mode):
    for data in ({"programme_id": "abc"}, {"programme_id": "1000", "academic_year": "25"}):
        r = client.post("/snapshot/create", data=data)
        assert r.headers["location"].startswith("/snapshot/new")
    assert archive.list_dumps() == []


def test_two_captures_coexist(tmp_data):
    a = _store(academic_year="2025-2026")
    b = _store(academic_year="2025-2026", force=True)
    assert a.dump_id != b.dump_id
    assert {d.dump_id for d in archive.list_dumps()} == {a.dump_id, b.dump_id}
    assert a.manifest()["source"] == {"kind": "demo"}


def test_unknown_capture_is_an_error_not_a_fallback(tmp_data):
    for kw in ({"academic_year": "2019-2020"},
               {"academic_year": "2025-2026", "label": "nope"}):
        with pytest.raises(ValueError):
            DemoSource().fetch(SnapshotRequest(programme_id="1000", **kw))
    assert archive.list_dumps() == []


def test_api_mode_never_uses_demo_data(monkeypatch):
    monkeypatch.setattr(config, "SOURCE_MODE", "api")
    assert registry.active_source().kind == "api"
    monkeypatch.setattr(config, "SOURCE_MODE", "demo")
    assert registry.active_source().kind == "demo"


def test_unknown_mode_rejected(monkeypatch):
    monkeypatch.setattr(config, "SOURCE_MODE", "bogus")
    with pytest.raises(ValueError):
        registry.validate_mode()
    assert cli.main(["source"]) == 2


def test_cli_exit_codes(tmp_data, monkeypatch, capsys):
    monkeypatch.setattr(config, "SOURCE_MODE", "api")
    assert cli.main(["snapshot", "--programme", "1000"]) == 3
    assert "not configured" in capsys.readouterr().err
    assert archive.list_dumps() == []
    monkeypatch.setattr(config, "SOURCE_MODE", "demo")
    assert cli.main(["snapshot", "--programme", "1000", "--label", "final"]) == 0
    assert len(archive.list_dumps()) == 1


def test_stored_snapshot_verifies_clean(tmp_data, capsys):
    d = _store()
    assert cli.main(["verify", d.dump_id]) == 0
    assert "OK" in capsys.readouterr().out


def test_second_store_never_overwrites(tmp_data):
    a = _store()
    before = (a.path / "manifest.json").read_bytes()
    b = _store(force=True)
    assert a.path != b.path
    assert (a.path / "manifest.json").read_bytes() == before


def test_an_unchanged_snapshot_is_refused_and_names_the_latest(tmp_data):
    from app.sources.ingest import DuplicateSnapshot
    a = _store(academic_year="2025-2026")
    with pytest.raises(DuplicateSnapshot) as exc:
        _store(academic_year="2025-2026")
    assert exc.value.dump_id == a.dump_id
    assert f"No change since {a.dump_id}" in str(exc.value)
    assert [d.dump_id for d in archive.list_dumps()] == [a.dump_id]


def test_a_changed_scope_or_content_is_not_a_duplicate(tmp_data):
    _store(academic_year="2025-2026")
    _store(academic_year="2026-2027")
    assert len(archive.list_dumps()) == 2
    snap = DemoSource().fetch(SnapshotRequest(programme_id="1000", academic_year="2025-2026"))
    scoped = Snapshot(manifest={**snap.manifest, "scope": {"semester": "Semester 1", "block": ""}},
                      model=snap.model)
    store_snapshot(scoped)
    assert len(archive.list_dumps()) == 3


def test_duplicate_is_judged_against_the_latest_snapshot_only(tmp_data, monkeypatch):
    import copy
    from datetime import datetime, timedelta, timezone
    ticks = iter(range(100))

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2030, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=next(ticks))

    monkeypatch.setattr(archive, "datetime", Clock)
    snap = DemoSource().fetch(SnapshotRequest(programme_id="1000", academic_year="2025-2026"))
    edited_model = copy.deepcopy(snap.model)
    edited_model["programme"]["name"] += " (edited)"
    edited = Snapshot(manifest=snap.manifest, model=edited_model)
    store_snapshot(snap)
    store_snapshot(edited)
    store_snapshot(snap)
    assert len(archive.list_dumps()) == 3


def test_cli_refuses_a_duplicate_unless_forced(tmp_data, monkeypatch, capsys):
    monkeypatch.setattr(config, "SOURCE_MODE", "demo")
    args = ["snapshot", "--programme", "1000", "--label", "final"]
    assert cli.main(args) == 0
    first = capsys.readouterr().out.strip()
    assert cli.main(args) == 4
    err = capsys.readouterr().err
    assert f"No change since {first}" in err and "--force" in err
    assert len(archive.list_dumps()) == 1
    assert cli.main(args + ["--force"]) == 0
    assert len(archive.list_dumps()) == 2


def test_web_duplicate_is_a_done_job_pointing_at_the_existing_snapshot(client, demo_mode):
    from app.ui import jobs
    data = {"programme_id": "1000", "academic_year": "2025-2026", "label": "final"}

    def run():
        r = client.post("/snapshot/create", data=data)
        job_id = r.headers["location"].split("/")[-1]
        for _ in range(100):
            if jobs.get(job_id).status != "running":
                break
            time.sleep(0.05)
        return jobs.get(job_id)

    first = run()
    assert first.status == "done"
    second = run()
    assert second.status == "done"
    assert second.result == first.result
    assert f"No change since {first.result}" in second.error
    assert len(archive.list_dumps()) == 1


def test_hourly_cap_blocks_creation_even_when_forced(tmp_data, monkeypatch):
    from app.sources.ingest import SnapshotRateLimited
    monkeypatch.setattr(config, "MAX_SNAPSHOTS_PER_HOUR", 2)
    _store(academic_year="2025-2026")
    _store(academic_year="2026-2027")
    with pytest.raises(SnapshotRateLimited, match="2 new snapshots per hour"):
        _store(academic_year="2025-2026", force=True)
    assert len(archive.list_dumps()) == 2


def test_snapshots_older_than_an_hour_do_not_count(tmp_data, monkeypatch):
    from app.sources.ingest import recent_snapshot_count
    monkeypatch.setattr(config, "MAX_SNAPSHOTS_PER_HOUR", 1)
    old = config.DUMPS_DIR / "20200101T000000Z__programme-1000__old"
    old.mkdir(parents=True)
    assert recent_snapshot_count() == 0
    _store()
    assert recent_snapshot_count() == 1


def test_cap_zero_means_no_cap(tmp_data, monkeypatch):
    monkeypatch.setattr(config, "MAX_SNAPSHOTS_PER_HOUR", 0)
    for _ in range(3):
        _store(force=True)
    assert len(archive.list_dumps()) == 3


def test_web_and_cli_report_the_cap(client, demo_mode, monkeypatch, capsys):
    monkeypatch.setattr(config, "MAX_SNAPSHOTS_PER_HOUR", 1)
    _store()
    r = client.post("/snapshot/create", data={"programme_id": "1000", "label": "final"})
    assert r.status_code == 303 and r.headers["location"].startswith("/snapshot/new")
    assert "per+hour" in r.headers["location"] or "per%20hour" in r.headers["location"]
    assert cli.main(["snapshot", "--programme", "1000", "--label", "final"]) == 5
    assert "per hour" in capsys.readouterr().err
    assert len(archive.list_dumps()) == 1
