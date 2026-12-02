import json
import re
import shutil
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config
from builders import add_course, record_of

FIXTURE_DATA_DIR = Path(__file__).resolve().parent / "fixtures" / "dumps"
DEMO_A = "20260101T000000Z__programme-1000__demo"
DEMO_B = "20270101T000000Z__programme-1000__demo"


def _patched_client(monkeypatch, tmp_path, dumps_dir):
    if not (dumps_dir / DEMO_A).is_dir():
        pytest.skip(f"demo dumps not available at {dumps_dir}")
    monkeypatch.setattr(config, "DATA_DIR", dumps_dir.parent)
    monkeypatch.setattr(config, "DUMPS_DIR", dumps_dir)
    monkeypatch.setattr(config, "REPORTS_DIR", tmp_path / "reports")
    monkeypatch.setattr(config, "INDEX_DB", tmp_path / "index.sqlite")
    monkeypatch.setattr(config, "OVERRIDES_DB", tmp_path / "overrides.sqlite")
    monkeypatch.setattr(config, "AUDIT_LOG", tmp_path / "audit.jsonl")
    from app.main import app
    return TestClient(app)


@pytest.fixture
def reports_client(tmp_path, monkeypatch):
    return _patched_client(monkeypatch, tmp_path, FIXTURE_DATA_DIR)


@pytest.fixture
def union_client(tmp_path, monkeypatch):
    dst = tmp_path / "dumps"
    shutil.copytree(FIXTURE_DATA_DIR, dst)
    model_path = dst / DEMO_B / "model.json"
    model = json.loads(model_path.read_text(encoding="utf-8"))
    add_course(model, {
        "id": "1104", "name": "Demo Elective (new in B)",
        "changed_at": 1782864000, "archived": False,
        "visible": True,
        "curriculum_ref": record_of(model, "1101")["curriculum_ref"],
        "fields": {"course_code": {"value": "DEMO-04"},
                   "name": {"value": "Demo Elective (new in B)"}},
    })
    model_path.write_text(json.dumps(model), encoding="utf-8")
    return _patched_client(monkeypatch, tmp_path, dst)


def _run_report(client, **form) -> dict:
    from app.ui import jobs
    r = client.post("/reports", data=form, follow_redirects=False)
    assert r.status_code == 303, r.text
    loc = r.headers["location"]
    assert loc.startswith("/jobs/"), loc
    job_id = loc.rsplit("/", 1)[-1]
    for _ in range(200):
        job = jobs.get(job_id)
        if job and job.status != "running":
            break
        time.sleep(0.05)
    job = jobs.get(job_id)
    assert job is not None and job.status != "running", "report job never finished"
    snap = job.snapshot()
    snap["id"] = job_id
    return snap


def _b_options(html: str) -> list[str]:
    sel = re.search(r'name="snapshot_b".*?</select>', html, re.S).group(0)
    return re.findall(r'<option value="([^"]+)"', sel)


def _course_options(html: str) -> list[str]:
    sel = re.search(r'name="course_codes".*?</select>', html, re.S).group(0)
    return re.findall(r'<option value="([^"]+)"', sel)


def test_reports_page_renders_form(reports_client):
    r = reports_client.get("/reports")
    assert r.status_code == 200
    body = r.text
    assert 'name="snapshot_a"' in body and 'name="snapshot_b"' in body
    assert 'name="rules"' in body and 'name="include_verdicts"' in body
    assert 'id="report-kind"' in body
    assert DEMO_A in body


def test_checks_report_builds_and_downloads(reports_client):
    snap = _run_report(
        reports_client,
        kind="checks",
        snapshot_a=DEMO_A,
        rules=["R06", "R07"],
        include_verdicts=["fail", "warn", "pass"],
        page_size="a4",
        format="md",
    )
    assert snap["status"] == "done", snap["error"]
    assert snap["results"] == ["report.md"]
    out = config.REPORTS_DIR / snap["id"] / "report.md"
    assert out.is_file() and out.stat().st_size > 0
    r = reports_client.get(f"/reports/{snap['id']}/report.md")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/plain")
    assert len(r.content) > 0
    page = reports_client.get(f"/jobs/{snap['id']}")
    assert f"/reports/{snap['id']}/report.md" in page.text


def test_diff_report_builds(reports_client):
    snap = _run_report(
        reports_client,
        kind="diff",
        snapshot_a=DEMO_A,
        snapshot_b=DEMO_B,
        rules=["R06"],
        include_verdicts=["fail", "warn", "pass"],
        page_size="a3-landscape",
        format="md",
    )
    assert snap["status"] == "done", snap["error"]
    assert snap["results"] == ["report.md"]


def test_bad_spec_flashes_and_does_not_start_a_job(reports_client):
    from app.ui import jobs
    before = len(jobs.report_jobs())
    r = reports_client.post(
        "/reports",
        data={"kind": "checks", "snapshot_a": "does-not-exist",
              "rules": ["R06"], "include_verdicts": ["fail"]},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert r.headers["location"].startswith("/reports?msg=")
    assert len(jobs.report_jobs()) == before


def test_no_rules_selected_is_a_friendly_error(reports_client):
    r = reports_client.post(
        "/reports",
        data={"kind": "checks", "snapshot_a": DEMO_A,
              "include_verdicts": ["fail"]},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert "msg=" in r.headers["location"]


def test_report_download_refuses_path_traversal(reports_client):
    snap = _run_report(
        reports_client, kind="checks", snapshot_a=DEMO_A,
        rules=["R06"], include_verdicts=["fail", "warn", "pass"], format="md",
    )
    for evil in ["..%2f..%2fconfig.py", "..%2f..%2f..%2fetc%2fpasswd", "nope.md"]:
        r = reports_client.get(f"/reports/{snap['id']}/{evil}")
        assert r.status_code == 404, evil


def test_snapshot_b_fragment_filters_to_same_programme(reports_client):
    r = reports_client.get("/reports/snapshot-b-options",
                           params={"snapshot_a": DEMO_A})
    assert r.status_code == 200
    assert DEMO_A not in r.text
    assert _b_options(r.text) == [DEMO_B]
    assert 'name="snapshot_b"' in r.text and 'id="report-b"' in r.text
    r = reports_client.get("/reports/snapshot-b-options",
                           params={"snapshot_a": DEMO_B})
    assert _b_options(r.text) == [DEMO_A]


def test_snapshot_b_fragment_full_list_without_a(reports_client):
    empty = reports_client.get("/reports/snapshot-b-options",
                               params={"snapshot_a": ""})
    unknown = reports_client.get("/reports/snapshot-b-options",
                                 params={"snapshot_a": "no-such-dump"})
    assert empty.status_code == unknown.status_code == 200
    for r in (empty, unknown):
        assert _b_options(r.text) == [DEMO_B, DEMO_A]


def test_reports_page_select_carries_htmx_attrs(reports_client):
    body = reports_client.get("/reports").text
    sel = body.split('name="snapshot_a"', 1)[1].split(">", 1)[0]
    assert 'hx-get="/reports/snapshot-b-options"' in sel
    assert 'hx-trigger="change"' in sel
    assert 'hx-target="#report-b"' in sel
    assert _b_options(body) == [DEMO_B, DEMO_A]


def test_reports_page_renders_courses_multiselect(reports_client):
    body = reports_client.get("/reports").text
    assert 'name="course_codes" multiple size="8"' in body
    assert '<input type="text" name="course_codes"' not in body
    assert 'id="report-courses"' in body
    assert "pick a snapshot first" in body
    assert _course_options(body) == []
    assert "none selected = every course in scope" in body
    assert "comma" not in body.lower()
    assert "whole-programme report" in body
    sel = body.split('name="course_codes"', 1)[1].split(">", 1)[0]
    assert 'hx-get="/reports/course-options"' in sel
    assert "change[event.target.name='snapshot_a'] from:body" in sel
    assert "change[event.target.name='snapshot_b'] from:body" in sel
    assert "change[event.target.name='kind'] from:body" in sel
    assert "[name='snapshot_a'],[name='snapshot_b']" in sel
    assert "[name='course_codes']" in sel


def test_course_options_fragment_lists_a_courses(union_client):
    r = union_client.get("/reports/course-options",
                         params={"snapshot_a": DEMO_A, "kind": "checks"})
    assert r.status_code == 200
    assert _course_options(r.text) == ["DEMO-01", "DEMO-02", "DEMO-03"]
    assert "DEMO-01 — Foundations of Demo Studies" in r.text
    assert 'name="course_codes"' in r.text and 'id="report-courses"' in r.text


def test_course_options_fragment_union_for_diff(union_client):
    r = union_client.get("/reports/course-options", params={
        "snapshot_a": DEMO_A, "snapshot_b": DEMO_B, "kind": "diff"})
    assert _course_options(r.text) == [
        "DEMO-01", "DEMO-02", "DEMO-03", "DEMO-04"]
    r = union_client.get("/reports/course-options", params={
        "snapshot_a": DEMO_A, "snapshot_b": DEMO_B, "kind": "checks"})
    assert _course_options(r.text) == ["DEMO-01", "DEMO-02", "DEMO-03"]


def test_course_options_fragment_empty_without_snapshot(reports_client):
    for params in ({}, {"snapshot_a": "no-such-dump"}):
        r = reports_client.get("/reports/course-options", params=params)
        assert r.status_code == 200
        assert _course_options(r.text) == []
        assert "pick a snapshot first" in r.text
        assert "disabled" in r.text


def test_course_options_fragment_reselects_still_valid_codes(union_client):
    r = union_client.get("/reports/course-options", params=[
        ("snapshot_a", DEMO_A), ("snapshot_b", DEMO_B), ("kind", "diff"),
        ("course_codes", "DEMO-03"), ("course_codes", "DEMO-01"),
        ("course_codes", "DEMO-GONE")])
    body = r.text
    assert 'value="DEMO-03" selected' in body
    assert 'value="DEMO-01" selected' in body
    assert 'value="DEMO-02" selected' not in body
    assert "DEMO-GONE" not in body


def test_post_maps_multiselect_values_into_spec(reports_client, monkeypatch):
    from types import SimpleNamespace
    from app.ui import jobs
    seen = {}

    def fake_start(spec, fmt="md"):
        seen["spec"], seen["fmt"] = spec, fmt
        return SimpleNamespace(id="job-parse-only")

    monkeypatch.setattr(jobs, "start_report", fake_start)
    r = reports_client.post("/reports", data={
        "kind": "checks", "snapshot_a": DEMO_A,
        "course_codes": ["DEMO-02", "  ", " DEMO-01"],
        "rules": ["R06"], "include_verdicts": ["fail"],
    }, follow_redirects=False)
    assert r.status_code == 303
    assert seen["fmt"] == "md"
    assert seen["spec"].course_codes == ("DEMO-02", "DEMO-01")

    seen.clear()
    r = reports_client.post("/reports", data={
        "kind": "checks", "snapshot_a": DEMO_A,
        "rules": ["R06"], "include_verdicts": ["fail"],
    }, follow_redirects=False)
    assert r.status_code == 303
    assert seen["spec"].course_codes == ()


def test_diff_report_scope_note_honours_multiselect(reports_client):
    snap = _run_report(
        reports_client,
        kind="diff", snapshot_a=DEMO_A, snapshot_b=DEMO_B,
        course_codes=["DEMO-02"],
        rules=["R06"], include_verdicts=["fail", "warn", "pass"],
        format="md",
    )
    assert snap["status"] == "done", snap["error"]
    md = (config.REPORTS_DIR / snap["id"] / "report.md").read_text(
        encoding="utf-8")
    assert "1 of 3 courses" in md


def test_pdf_without_typst_fails_cleanly(reports_client, monkeypatch):
    import app.reports.compile as compile_mod
    monkeypatch.setattr(compile_mod, "TYPST_BIN", "typst-absent-for-tests")
    snap = _run_report(
        reports_client, kind="checks", snapshot_a=DEMO_A,
        rules=["R06"], include_verdicts=["fail", "warn", "pass"],
        page_size="a4", format="pdf",
    )
    assert snap["status"] == "failed"
    assert "typst" in snap["error"].lower()
    assert "report.typ" in snap["results"]
    r = reports_client.get(f"/reports/{snap['id']}/report.typ")
    assert r.status_code == 200 and len(r.content) > 0


def test_dockerfile_installs_verified_typst():
    df = (Path(__file__).resolve().parent.parent / "docker" / "Dockerfile").read_text()
    assert "AS typst" in df
    assert "TYPST_SHA256" in df and "sha256sum -c" in df
    assert "COPY --from=typst /usr/local/bin/typst /usr/local/bin/typst" in df


def test_post_refuses_too_many_or_over_long_course_codes(reports_client, monkeypatch):
    from app.reports import spec as rspec
    from app.ui import jobs
    started = []
    monkeypatch.setattr(jobs, "start_report", lambda *a, **k: started.append(a))
    base = {"kind": "checks", "snapshot_a": DEMO_A,
            "rules": ["R06"], "include_verdicts": ["fail"]}
    many = [f"C-{i}" for i in range(rspec.MAX_COURSE_CODES + 1)]
    r = reports_client.post("/reports", data={**base, "course_codes": many},
                            follow_redirects=False)
    assert r.status_code == 400
    assert "Too many courses" in r.text
    r = reports_client.post(
        "/reports", data={**base, "course_codes": ["x" * (rspec.MAX_COURSE_CODE_LEN + 1)]},
        follow_redirects=False)
    assert r.status_code == 400
    assert "too long" in r.text
    assert started == []


def test_post_dedups_course_codes_preserving_order(reports_client, monkeypatch):
    from types import SimpleNamespace
    from app.ui import jobs
    seen = {}

    def fake_start(spec, fmt="md"):
        seen["spec"] = spec
        return SimpleNamespace(id="job-parse-only")

    monkeypatch.setattr(jobs, "start_report", fake_start)
    r = reports_client.post("/reports", data={
        "kind": "checks", "snapshot_a": DEMO_A,
        "course_codes": ["DEMO-02", "DEMO-01", "DEMO-02"],
        "rules": ["R06"], "include_verdicts": ["fail"]}, follow_redirects=False)
    assert r.status_code == 303
    assert seen["spec"].course_codes == ("DEMO-02", "DEMO-01")


def test_a_bad_pdf_timeout_refuses_to_start(monkeypatch):
    import importlib

    import pytest

    from app.web import backends
    from app.reports import compile as report_compile
    monkeypatch.setenv("CURRICULOOM_TYPST_TIMEOUT", "abc")
    with pytest.raises(SystemExit) as refusal:
        importlib.reload(backends)
    assert "CURRICULOOM_TYPST_TIMEOUT" in str(refusal.value)
    monkeypatch.delenv("CURRICULOOM_TYPST_TIMEOUT")
    importlib.reload(report_compile)
    importlib.reload(backends)
