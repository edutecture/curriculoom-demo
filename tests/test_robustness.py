from __future__ import annotations

import json
import os

import pytest
from fastapi.testclient import TestClient

from app import config, extensions
from app.demo import generate
from app.store import archive
from app.store.archive import Dump
from app.ui import jobs
from app.validation import selection
from app.validation.engine import run_validation
from conftest import flagged_model_dict, small_model_dict, write_dump

GOOD = "20260914T000000Z__programme-100__good"
BAD = "20260915T000000Z__programme-100__untagged"


@pytest.fixture
def client(tmp_data):
    from app.main import app
    return TestClient(app, follow_redirects=False)


def _subset_report(dump_id=GOOD, ids=("R06",)):
    dump = write_dump(dump_id, small_model_dict())
    rep = run_validation(dump, set(ids))
    dump.write_validation(rep)
    return dump


def test_engine_stamps_run_ids(tmp_data):
    dump = write_dump(GOOD, small_model_dict())
    rep = run_validation(dump, {"R06"})
    assert rep["rules_run_ids"] == ["R06"] and rep["rules_selected"] == ["R06"]


def test_widened_selection_reports_rules_not_run(tmp_data, monkeypatch):
    dump = _subset_report()
    monkeypatch.setattr(config, "RULES", "")
    rep = dump.validation()
    others = sorted(set(selection.available_ids()) - {"R06"})
    assert [r["id"] for r in rep["rules"]] == ["R06"]
    assert rep["rules_selected"] == ["R06"]
    assert rep["rules_run_ids"] == ["R06"]
    assert rep["rules_not_run"] == others
    assert rep["summary"]["complete"] is False
    assert rep["summary"]["rules_run"] == 1


def test_full_run_is_complete_and_unchanged(tmp_data):
    dump = write_dump(GOOD, small_model_dict())
    full = run_validation(dump)
    dump.write_validation(full)
    rep = dump.validation()
    assert rep["rules_not_run"] == [] and rep["summary"]["complete"] is True
    assert [r["id"] for r in rep["rules"]] == [r["id"] for r in full["rules"]]
    assert rep["summary"]["worst"] == full["summary"]["worst"]
    assert rep["summary"]["findings"] == full["summary"]["findings"]


def test_archived_report_without_run_ids_derives_them(tmp_data):
    dump = write_dump(GOOD, small_model_dict())
    rep = run_validation(dump, {"R06"})
    for key in ("rules_run_ids",):
        rep.pop(key)
    out = selection.apply(rep, selection.available_ids())
    assert out["rules_run_ids"] == ["R06"]
    assert out["rules_not_run"] == sorted(set(selection.available_ids()) - {"R06"})


def test_pages_and_api_show_not_run_notice(client, monkeypatch):
    _subset_report()
    monkeypatch.setattr(config, "RULES", "")
    note = "selected checks have not been run for this snapshot"
    for path in (f"/dumps/{GOOD}/validation", "/", "/courses/DEMO-01"):
        r = client.get(path)
        assert r.status_code == 200, path
        assert note in r.text and "re-run validation" in r.text, path
    monkeypatch.setattr(config, "API_TOKEN", "tok")
    r = client.get(f"/api/v1/dumps/{GOOD}/validation",
                   headers={"Authorization": "Bearer tok"})
    data = r.json()["data"]
    assert data["rules_not_run"] and data["summary"]["complete"] is False
    assert data["rules_run_ids"] == ["R06"]


def test_complete_report_shows_no_notice(client):
    dump = write_dump(GOOD, small_model_dict())
    dump.write_validation(run_validation(dump))
    for path in (f"/dumps/{GOOD}/validation", "/"):
        assert "have not been run" not in client.get(path).text


def test_empty_selection_wording_and_job_log(client, monkeypatch):
    dump = write_dump(GOOD, small_model_dict())
    monkeypatch.setattr(config, "RULES", "none")
    dump.write_validation(run_validation(dump))
    text = client.get(f"/dumps/{GOOD}/validation").text
    assert "No checks are selected" in text and "CURRICULOOM_RULES" in text
    assert "app/validation/rules/" not in text
    job = jobs.Job(id="t1", kind="dump", title="t")
    jobs._validate_defensively(job, dump)
    assert any("No checks are selected" in line and "stored report is kept" in line
               for line in job.lines)
    assert not any("0 fail" in line for line in job.lines)


def test_generator_refuses_foreign_snapshot_dir(tmp_path, capsys):
    out = tmp_path / "real"
    foreign = out / "20260101T000000Z__programme-1__real"
    foreign.mkdir(parents=True)
    (foreign / "manifest.json").write_text("{}", encoding="utf-8")
    (foreign / "raw.txt").write_text("precious", encoding="utf-8")
    assert generate.main(["--out", str(out)]) == 2
    assert "did not create" in capsys.readouterr().err
    assert (foreign / "manifest.json").is_file() and (foreign / "raw.txt").is_file()
    assert [p.name for p in out.iterdir()] == [foreign.name]


def test_generator_refuses_stray_file_and_unmarked_lookalike(tmp_path):
    out = tmp_path / "o"
    generate.generate(out)
    mine = sorted(p for p in out.iterdir())
    (out / "notes.txt").write_text("x", encoding="utf-8")
    assert generate.main(["--out", str(out)]) == 2
    assert sorted(p for p in out.iterdir() if p.is_dir()) == mine
    (out / "notes.txt").unlink()
    (mine[0] / generate.MARKER).unlink()
    assert generate.main(["--out", str(out)]) == 2
    assert (mine[0] / "manifest.json").is_file()


def test_generator_regenerates_its_own_output(tmp_path):
    out = tmp_path / "o"
    first = generate.generate(out)
    assert generate.generate(out) == first
    assert all((out / n / generate.MARKER).is_file() for n in first)


def test_generator_refuses_a_marked_folder_holding_other_files(tmp_path):
    out = tmp_path / "o"
    first = generate.generate(out)
    extra = out / first[0] / "notes.txt"
    extra.write_text("keep me", encoding="utf-8")
    assert generate.main(["--out", str(out)]) == 2
    assert extra.read_text(encoding="utf-8") == "keep me"
    assert all((out / n / "model.json").is_file() for n in first)


@pytest.fixture
def mixed(tmp_data, monkeypatch):
    monkeypatch.setattr(extensions, "vocabulary_adapter", lambda: None)
    write_dump(GOOD, small_model_dict())
    untagged = small_model_dict()
    untagged.pop("vocabulary", None)
    write_dump(BAD, untagged)
    return tmp_data


def test_untagged_snapshot_is_skipped_in_list_views(mixed, client, monkeypatch):
    from app.web import templating
    with pytest.raises(archive.UnsupportedVocabulary):
        archive.get_dump(BAD).model()
    assert templating._latest_dump().dump_id == GOOD
    r = client.get("/dumps")
    assert r.status_code == 200
    assert "unsupported format" in r.text
    assert f'href="/dumps/{BAD}"' not in r.text and f"/dumps/{BAD}/export" not in r.text
    assert f'href="/dumps/{GOOD}"' in r.text
    for path in ("/", "/courses", "/compare", "/fields", "/reports"):
        assert client.get(path).status_code == 200, path
    assert client.post("/index/rebuild").status_code == 303
    from app.store.index import rebuild
    assert rebuild()["dumps"] == 1
    monkeypatch.setattr(config, "API_TOKEN", "tok")
    r = client.get("/api/v1/dumps", headers={"Authorization": "Bearer tok"})
    rows = {d["id"]: d for d in r.json()["data"]["dumps"]}
    assert rows[BAD]["supported"] is False and rows[GOOD]["supported"] is True


def test_untagged_snapshot_detail_is_a_friendly_error(mixed, client, monkeypatch):
    archive.get_dump(BAD).write_validation(
        {"rules": [{"id": "R06", "findings": []}], "summary": {}})
    for path in (f"/dumps/{BAD}", f"/dumps/{BAD}/validation",
                 f"/dumps/{BAD}/courses/201"):
        r = client.get(path)
        assert 400 <= r.status_code < 500, path
        assert "not supported by this installation" in r.text and BAD in r.text
    monkeypatch.setattr(config, "API_TOKEN", "tok")
    r = client.get(f"/api/v1/dumps/{BAD}/model", headers={"Authorization": "Bearer tok"})
    assert 400 <= r.status_code < 500 and r.json()["ok"] is False


def _validated(dump_id: str):
    dump = write_dump(dump_id, flagged_model_dict())
    dump.write_validation(run_validation(dump))
    return dump


@pytest.mark.parametrize("nxt", [
    "//evil.example/x", "///evil.example", "/\\evil.example", "/a\\b",
    "https://evil.example/", "/x://evil", "/ok\r\nSet-Cookie: a=b", "evil"])
def test_override_next_rejects_offsite(client, nxt):
    _validated(GOOD)
    r = client.post(f"/dumps/{GOOD}/overrides",
                    data={"rule_id": "R06", "course_code": "DEMO-01", "next": nxt})
    assert r.status_code == 303
    assert r.headers["location"].startswith(f"/dumps/{GOOD}/validation")


def test_override_next_accepts_local_path(client):
    _validated(GOOD)
    r = client.post(f"/dumps/{GOOD}/overrides",
                    data={"rule_id": "R06", "course_code": "DEMO-01",
                          "next": "/courses/DEMO-01?ay=2025-2026"})
    assert r.headers["location"].startswith("/courses/DEMO-01?ay=2025-2026")


@pytest.fixture
def create(client, monkeypatch):
    monkeypatch.setattr(config, "SOURCE_MODE", "demo")
    started = []
    monkeypatch.setattr(jobs, "start_snapshot",
                        lambda source, req: started.append(req) or jobs.Job(
                            id="j1", kind="dump", title="t"))
    return client, started


def test_snapshot_create_respects_running_job_cap(create, monkeypatch):
    client, started = create
    monkeypatch.setattr(jobs, "running_snapshot_count", lambda: jobs.MAX_RUNNING_JOBS)
    r = client.post("/snapshot/create", data={"programme_id": "1000"})
    assert r.status_code == 303 and r.headers["location"].startswith("/snapshot/new")
    assert "already%20running" in r.headers["location"] and not started
    monkeypatch.setattr(jobs, "running_snapshot_count", lambda: 0)
    r = client.post("/snapshot/create", data={"programme_id": "1000"})
    assert r.headers["location"] == "/jobs/j1" and len(started) == 1


@pytest.mark.parametrize("field,value", [
    ("label", "x" * 61), ("label", "bad\nlabel"), ("semester", "s" * 61),
    ("block", "b" * 61), ("block", "tab\there")])
def test_snapshot_create_validates_text_fields(create, field, value):
    client, started = create
    r = client.post("/snapshot/create", data={"programme_id": "1000", field: value})
    assert r.status_code == 303 and r.headers["location"].startswith("/snapshot/new?msg=")
    assert not started


def test_snapshot_create_passes_clean_fields(create):
    client, started = create
    client.post("/snapshot/create", data={
        "programme_id": "1000", "label": " final ", "semester": "Semester 1"})
    assert (started[0].label, started[0].semester) == ("final", "Semester 1")


def test_manifest_write_is_atomic(tmp_data, monkeypatch):
    dump = write_dump(GOOD, small_model_dict())
    seen = []
    real = os.replace

    def watching(src, dst):
        seen.append(json.loads(open(dst, encoding="utf-8").read()))
        assert json.loads(open(src, encoding="utf-8").read())["new"] is True
        return real(src, dst)

    monkeypatch.setattr(archive.os, "replace", watching)
    dump.write_manifest({"new": True})
    dump.write_model({"new": True, "vocabulary": archive.VOCABULARY})
    assert len(seen) == 2
    assert dump.manifest()["new"] is True
    assert not [p for p in dump.path.iterdir() if p.name.endswith(".tmp")]


def test_truncated_or_missing_manifest_is_in_progress(tmp_data, client):
    ok = write_dump(GOOD, small_model_dict())
    half = Dump.create("100", "half")
    (half.path / "manifest.json").write_text('{"status": "comp', encoding="utf-8")
    nomanifest = Dump.create("100", "nomanifest")
    ids = [d.dump_id for d in archive.list_dumps()]
    assert ids == [ok.dump_id]
    assert {half.dump_id, nomanifest.dump_id} <= {
        d.dump_id for d in archive.list_dumps(include_in_progress=True)}
    for path in ("/dumps", "/", "/courses", "/compare"):
        assert client.get(path).status_code == 200, path
    r = client.get(f"/dumps/{half.dump_id}")
    assert r.status_code == 409 and "still being written" in r.text


def test_store_snapshot_writes_manifest_last(tmp_data, client, monkeypatch):
    from app.sources.demo import DemoSource
    from app.sources.base import SnapshotRequest
    from app.sources.ingest import store_snapshot
    during = {}
    real = Dump.write_manifest

    def spying(self, manifest):
        assert (self.path / "model.json").is_file()
        during["listed"] = [d.dump_id for d in archive.list_dumps()]
        during["status"] = client.get("/dumps").status_code
        return real(self, manifest)

    monkeypatch.setattr(Dump, "write_manifest", spying)
    dump = store_snapshot(DemoSource().fetch(SnapshotRequest("1000", "2025-2026")))
    assert dump.dump_id not in during["listed"] and during["status"] == 200
    assert dump.dump_id in [d.dump_id for d in archive.list_dumps()]


def test_the_archive_folder_itself_is_not_a_snapshot(client):
    write_dump(GOOD, small_model_dict())
    for dump_id in (".", "..", "./", GOOD + "/.", ""):
        assert archive.get_dump(dump_id) is None, dump_id
    assert archive.get_dump(GOOD) is not None
    for path in ("/dumps/%2E/export.zip", "/dumps/%2E/validation", "/dumps/%2E"):
        assert client.get(path).status_code == 404, path


def test_a_snapshot_still_being_written_is_not_exported(client):
    folder = config.DUMPS_DIR / "20260916T000000Z__programme-100__writing"
    (folder / "raw").mkdir(parents=True)
    (folder / "model.json").write_text('{"half": ', encoding="utf-8")
    assert client.get(f"/dumps/{folder.name}/export.zip").status_code == 409


@pytest.mark.parametrize("path", ["/reports/%00/report.md", "/reports/0123456789ab/%00"])
def test_a_nul_byte_in_a_report_path_is_not_found(client, path):
    assert client.get(path).status_code == 404


def test_banner_text_is_shown_only_when_this_server_wrote_it(client):
    forged = client.get("/?msg=Session%20expired%2C%20log%20in%20at%20evil.example")
    assert forged.status_code == 200 and "evil.example" not in forged.text
    r = client.post("/index/rebuild")
    location = r.headers["location"]
    assert r.status_code == 303 and "msg=" in location and "sig=" in location
    assert "Index rebuilt" in client.get(location).text
    assert "Index%20rebuilt" in location
    tampered = location.replace("Index%20rebuilt", "Index%20hijacked")
    assert "hijacked" not in client.get(tampered).text


def test_report_jobs_do_not_use_up_the_snapshot_cap(monkeypatch):
    monkeypatch.setattr(jobs, "_jobs", {})
    for i in range(jobs.MAX_RUNNING_JOBS + 1):
        jobs._register(jobs.Job(id=f"report{i}", kind="report", title="t"))
    assert jobs.running_snapshot_count() == 0
    jobs._register_capped(jobs.Job(id="snapshot", kind="dump", title="t"))
    assert "snapshot" in jobs._jobs

