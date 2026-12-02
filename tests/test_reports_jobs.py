from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from app.reports.spec import ReportSpec
from app.ui import jobs

FIXTURE_DATA_DIR = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
DEMO_Y1 = "20260101T000000Z__programme-1000__demo"
DEMO_Y2 = "20270101T000000Z__programme-1000__demo"


@pytest.fixture
def demo_data(tmp_path, monkeypatch):
    from app import config
    if not (FIXTURE_DATA_DIR / "dumps" / DEMO_Y1).is_dir():
        pytest.skip("demo dumps not available")
    monkeypatch.setattr(config, "DATA_DIR", FIXTURE_DATA_DIR)
    monkeypatch.setattr(config, "DUMPS_DIR", FIXTURE_DATA_DIR / "dumps")
    monkeypatch.setattr(config, "OVERRIDES_DB", tmp_path / "overrides.sqlite")
    monkeypatch.setattr(config, "INDEX_DB", tmp_path / "index.sqlite")
    monkeypatch.setattr(config, "AUDIT_LOG", tmp_path / "audit.jsonl")
    monkeypatch.setattr(config, "REPORTS_DIR", tmp_path / "reports")
    return tmp_path / "reports"


def _wait(job, timeout=30.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        snap = job.snapshot()
        if snap["status"] != "running":
            return snap
        time.sleep(0.05)
    raise AssertionError(f"job did not finish: {job.snapshot()}")


def _forget(job) -> None:
    with jobs._registry_lock:
        jobs._jobs.pop(job.id, None)


def test_a_markdown_checks_report_lands_in_its_own_directory(demo_data):
    job = jobs.start_report(ReportSpec(kind="checks", snapshot_a=DEMO_Y1),
                            fmt="md")
    snap = _wait(job)
    assert snap["status"] == "done", snap["error"]
    out = demo_data / job.id
    assert out.is_dir()
    written = sorted(p.name for p in out.iterdir())
    assert any(n.endswith(".md") for n in written)
    text = (out / snap["result"]).read_text(encoding="utf-8")
    assert text.startswith("# Checks")


def test_a_pdf_job_also_keeps_the_typ_source(demo_data):
    job = jobs.start_report(ReportSpec(kind="checks", snapshot_a=DEMO_Y1),
                            fmt="pdf")
    snap = _wait(job)
    out = demo_data / job.id
    assert any(p.suffix == ".typ" for p in out.iterdir()), \
        "the .typ source must be retained whether or not the compile succeeded"
    if snap["status"] == "done":
        assert (out / snap["result"]).suffix == ".pdf"
        assert snap["results"] == ["report.typ", "report.pdf"]
    else:
        assert "typst" in snap["error"].lower()


def test_a_bad_spec_fails_the_job_with_the_spec_error(demo_data):
    job = jobs.start_report(ReportSpec(kind="checks", snapshot_a="nope"))
    snap = _wait(job)
    assert snap["status"] == "failed"
    assert "nope" in snap["error"]


def test_an_unknown_output_format_fails_the_job(demo_data):
    job = jobs.start_report(ReportSpec(kind="checks", snapshot_a=DEMO_Y1),
                            fmt="docx")
    snap = _wait(job)
    assert snap["status"] == "failed"
    assert "docx" in snap["error"]


def test_report_jobs_have_their_own_cap(demo_data):
    assert isinstance(jobs.MAX_RUNNING_REPORT_JOBS, int)
    assert jobs.MAX_RUNNING_REPORT_JOBS > 0
    assert callable(jobs.running_report_count)
    job = jobs.start_report(ReportSpec(kind="checks", snapshot_a=DEMO_Y1))
    _wait(job)
    assert jobs.running_report_count() == 0


def test_a_running_dump_does_not_consume_report_capacity(demo_data):
    dump_job = jobs.Job(id="fake-dump-job", kind="dump", title="fake")
    report_job = jobs.Job(id="fake-report-job", kind="report", title="fake")
    try:
        jobs._register(dump_job)
        assert dump_job.status == "running"
        assert jobs.running_count() >= 1
        assert jobs.running_report_count() == 0, \
            "a running dump must not consume report capacity"
        jobs._register(report_job)
        assert jobs.running_report_count() == 1
        report_job.set_fields(status="done")
        assert jobs.running_report_count() == 0
    finally:
        _forget(dump_job)
        _forget(report_job)


def _aged(root: Path, *names: str) -> None:
    base = time.time() - 10_000
    for i, name in enumerate(names):
        os.utime(root / name, (base + i * 60, base + i * 60))


def _job_dir(n: int) -> str:
    return f"{n:012x}"


def test_retention_removes_the_oldest_report_directories(demo_data):
    demo_data.mkdir(parents=True, exist_ok=True)
    names = [_job_dir(i) for i in range(5)]
    for name in names:
        d = demo_data / name
        d.mkdir()
        (d / "report.md").write_text("x")
    _aged(demo_data, *names)
    removed = jobs.gc_reports(keep=2)
    assert len(removed) == 3
    assert sorted(p.name for p in demo_data.iterdir()) == names[3:]


def test_retention_only_removes_folders_named_like_a_job(sandbox):
    reports = sandbox / "reports"
    others = ["state", "2026-archive", _job_dir(0xabc).upper(), _job_dir(0xabc) + "0"]
    for name in others:
        (reports / name).mkdir()
        (reports / name / "keep.txt").write_text("x")
    (reports / _job_dir(2)).mkdir()
    assert jobs.gc_reports(keep=0) == [_job_dir(2)]
    assert sorted(p.name for p in reports.iterdir()) == sorted(others)


def test_retention_never_deletes_a_running_jobs_directory(demo_data):
    demo_data.mkdir(parents=True, exist_ok=True)
    live = jobs.Job(id=_job_dir(0xf), kind="report", title="fake")
    old1, old2 = _job_dir(1), _job_dir(2)
    for name in (live.id, old1, old2):
        (demo_data / name).mkdir()
    _aged(demo_data, live.id, old1, old2)
    try:
        jobs._register(live)
        removed = jobs.gc_reports(keep=0)
        assert sorted(removed) == [old1, old2]
        assert (demo_data / live.id).is_dir()
    finally:
        _forget(live)


def test_a_job_never_gcs_its_own_output(demo_data, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "REPORTS_KEEP", 1)
    demo_data.mkdir(parents=True, exist_ok=True)
    older = demo_data / _job_dir(1)
    older.mkdir()
    other = jobs.Job(id="concurrent-report-job", kind="report", title="fake")
    try:
        jobs._register(other)
        job = jobs.start_report(ReportSpec(kind="checks", snapshot_a=DEMO_Y1))
        snap = _wait(job)
        assert snap["status"] == "done", snap["error"]
        deadline = time.time() + 5.0
        while older.exists() and time.time() < deadline:
            time.sleep(0.02)
        assert not older.exists(), "the sweep never ran"
        assert (demo_data / job.id / snap["result"]).is_file()
    finally:
        _forget(other)


def test_retention_never_touches_the_snapshot_archive(demo_data):
    from app import config
    before = sorted(p.name for p in config.DUMPS_DIR.iterdir())
    demo_data.mkdir(parents=True, exist_ok=True)
    (demo_data / _job_dir(1)).mkdir()
    assert jobs.gc_reports(keep=0) == [_job_dir(1)]
    assert sorted(p.name for p in config.DUMPS_DIR.iterdir()) == before


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    from app import config
    data = tmp_path / "data"
    (data / "dumps" / "20260101T000000Z__programme-1__x").mkdir(parents=True)
    (data / "dumps" / "20260101T000000Z__programme-1__x" / "manifest.json").write_text("{}")
    (data / "reports").mkdir()
    monkeypatch.setattr(config, "DATA_DIR", data)
    monkeypatch.setattr(config, "DUMPS_DIR", data / "dumps")
    monkeypatch.setattr(config, "REPORTS_DIR", data / "reports")
    return data


def _archive_intact(data: Path) -> bool:
    return (data / "dumps" / "20260101T000000Z__programme-1__x"
            / "manifest.json").is_file()


def test_gc_refuses_a_reports_dir_that_contains_the_archive(sandbox, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "REPORTS_DIR", sandbox)
    assert jobs.gc_reports(keep=0) == []
    assert _archive_intact(sandbox)
    assert (sandbox / "reports").is_dir()


def test_gc_refuses_a_reports_dir_equal_to_the_archive(sandbox, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "REPORTS_DIR", sandbox / "dumps")
    assert jobs.gc_reports(keep=0) == []
    assert _archive_intact(sandbox)


def test_gc_refuses_an_empty_reports_dir_setting(sandbox, monkeypatch):
    from app import config
    monkeypatch.chdir(sandbox)
    for value in (Path(""), Path(".")):
        monkeypatch.setattr(config, "REPORTS_DIR", value)
        assert jobs.gc_reports(keep=0) == []
    assert _archive_intact(sandbox)


def test_gc_refuses_the_filesystem_root(sandbox, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "REPORTS_DIR", Path("/"))
    assert jobs.gc_reports(keep=0) == []


def test_gc_never_follows_a_symlink_out_of_the_reports_dir(sandbox):
    reports = sandbox / "reports"
    real, escape = _job_dir(1), _job_dir(2)
    (reports / real).mkdir()
    (reports / escape).symlink_to(sandbox / "dumps", target_is_directory=True)
    _aged(reports, escape, real)
    removed = jobs.gc_reports(keep=0)
    assert removed == [real], "only what was really deleted may be reported"
    assert _archive_intact(sandbox)
    assert (reports / escape).is_symlink()


def test_a_third_concurrent_report_is_refused_not_failed(demo_data):
    busy = [jobs.Job(id=f"busy-report-{i}", kind="report", title="fake")
            for i in range(jobs.MAX_RUNNING_REPORT_JOBS)]
    try:
        for j in busy:
            jobs._register(j)
        assert jobs.running_report_count() == jobs.MAX_RUNNING_REPORT_JOBS
        with pytest.raises(jobs.ReportCapacityError) as excinfo:
            jobs.start_report(ReportSpec(kind="checks", snapshot_a=DEMO_Y1))
        assert str(jobs.MAX_RUNNING_REPORT_JOBS) in str(excinfo.value)
        assert jobs.running_report_count() == jobs.MAX_RUNNING_REPORT_JOBS
        assert not demo_data.exists() or list(demo_data.iterdir()) == []
        busy[0].set_fields(status="done")
        _wait(jobs.start_report(ReportSpec(kind="checks", snapshot_a=DEMO_Y1)))
    finally:
        for j in busy:
            _forget(j)


def test_a_spec_with_a_broken_kind_fails_the_job_not_the_caller(demo_data):
    class Weird:
        kind = 7
        page_size = "a4"
    job = jobs.start_report(Weird())
    snap = _wait(job)
    assert snap["status"] == "failed"
    assert snap["error"]


def test_a_diff_report_job_runs(demo_data):
    job = jobs.start_report(ReportSpec(kind="diff", snapshot_a=DEMO_Y1,
                                       snapshot_b=DEMO_Y2), fmt="md")
    snap = _wait(job)
    assert snap["status"] == "done", snap["error"]
    text = (demo_data / job.id / snap["result"]).read_text(encoding="utf-8")
    assert text.startswith("# Changes")
