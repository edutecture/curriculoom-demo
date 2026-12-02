from __future__ import annotations

import csv
import io

import pytest
from fastapi.testclient import TestClient

from app import config, coverage
from app.reports import build
from app.reports.spec import ReportSpec, SpecError, validate_spec
from app.validation import selection
from app.validation.engine import run_validation
from conftest import small_model_dict, write_dump

DUMP = "20260101T000000Z__programme-100__cov"
DUMP_B = "20270101T000000Z__programme-100__cov"


def _manifest(dump_id, **extra):
    m = {"schema_version": 1, "dump_id": dump_id, "programme_id": "100",
         "label": "synth", "started_at": "2026-09-14T00:00:00+00:00",
         "finished_at": "2026-09-14T00:00:30+00:00", "status": "complete",
         "source_user": {"name": "T", "email": "t@example.org"},
         "programme": {"id": "100", "name": "Test Programme"},
         "curricula": [{"curriculum_ref": "90412"}],
         "counts": {}, "requests": [], "errors": []}
    m.update(extra)
    return m


def _validated(dump_id, *, drop=(), **manifest_extra):
    dump = write_dump(dump_id, model=small_model_dict(),
                      manifest=_manifest(dump_id, **manifest_extra))
    report = run_validation(dump)
    if drop:
        report["rules"] = [r for r in report["rules"] if r["id"] not in drop]
        report["rules_run_ids"] = [i for i in report["rules_run_ids"] if i not in drop]
    dump.write_validation(report)
    return dump


@pytest.fixture
def client(tmp_data):
    from app.main import app
    return TestClient(app)


def _a_rule():
    return sorted(selection.available_ids())[0]


def test_scope_note_for_a_semester_capture():
    note = coverage.scope_note({"scope": {"semester": "Semester 1", "block": ""},
                                "counts": {"courses_in_scope": 5, "courses_overall": 10}})
    assert note == "Scope: semester 1 - 5 of 10 courses"


def test_scope_note_for_fewer_courses_without_a_label_and_for_a_whole_capture():
    assert coverage.scope_note({"counts": {"courses_in_scope": 3, "courses_overall": 10}}) \
        .endswith("3 of 10 courses")
    assert coverage.scope_note({"counts": {"courses_in_scope": 10, "courses_overall": 10}}) == ""
    assert coverage.scope_note({}) == "" and coverage.scope_note(None) == ""


def test_an_empty_selection_is_never_complete(tmp_data, monkeypatch):
    dump = _validated(DUMP)
    assert dump.validation()["summary"]["complete"] is True
    monkeypatch.setattr(config, "RULES", "none")
    rep = dump.validation()
    assert rep["summary"]["complete"] is False
    assert rep["rules"] == [] and rep["rules_selected_now"] == []


def test_the_json_api_says_incomplete_for_an_empty_selection(client, tmp_data, monkeypatch):
    _validated(DUMP)
    monkeypatch.setattr(config, "RULES", "none")
    monkeypatch.setattr(config, "API_TOKEN", "tok")
    r = client.get(f"/api/v1/dumps/{DUMP}/validation",
                   headers={"Authorization": "Bearer tok"})
    assert r.status_code == 200
    assert r.json()["data"]["summary"]["complete"] is False


def _csv(r):
    return list(csv.reader(io.StringIO(r.text)))


def test_findings_csv_is_marked_complete_when_it_is(client, tmp_data):
    _validated(DUMP)
    r = client.get(f"/dumps/{DUMP}/findings.csv")
    rows = _csv(r)
    assert rows[0][-1] == "coverage"
    assert len(rows) > 1 and {row[-1] for row in rows[1:]} == {"complete"}
    assert "X-Checks-Not-Run" not in r.headers


def test_findings_csv_names_the_checks_that_were_not_run(client, tmp_data):
    _validated(DUMP, drop={"R06"})
    r = client.get(f"/dumps/{DUMP}/findings.csv")
    rows = _csv(r)
    assert rows[0][-1] == "coverage"
    assert len(rows) > 1
    assert {row[-1] for row in rows[1:]} == {"partial: R06 not run"}
    assert r.headers["X-Checks-Not-Run"] == "R06"


def test_findings_csv_with_no_selection(client, tmp_data, monkeypatch):
    _validated(DUMP)
    monkeypatch.setattr(config, "RULES", "none")
    r = client.get(f"/dumps/{DUMP}/findings.csv")
    assert _csv(r)[0][-1] == "coverage"
    assert r.headers["X-Checks-Not-Run"] == "none selected"


def test_findings_csv_marks_a_scope_narrowed_capture(client, tmp_data):
    _validated(DUMP, scope={"semester": "Semester 1", "block": ""},
               counts={"courses_in_scope": 1, "courses_overall": 2})
    r = client.get(f"/dumps/{DUMP}/findings.csv")
    last = {row[-1] for row in _csv(r)[1:]}
    assert len(last) == 1 and next(iter(last)).startswith("partial: scope semester 1 - 1 of 2")
    assert "semester 1" in r.headers["X-Snapshot-Scope"]


def test_actions_md_opens_with_a_notice_when_checks_were_not_run(client, tmp_data):
    _validated(DUMP, drop={"R06"})
    text = client.get(f"/dumps/{DUMP}/actions.md?status=").text
    assert text.startswith("> ")
    assert "R06" in text.splitlines()[0] and "partial" in text.splitlines()[0]


def test_actions_md_with_no_selection_does_not_say_nothing_to_chase(client, tmp_data, monkeypatch):
    _validated(DUMP)
    monkeypatch.setattr(config, "RULES", "none")
    r = client.get(f"/dumps/{DUMP}/actions.md")
    assert "Nothing to chase" not in r.text
    assert "No checks are selected" in r.text
    assert r.headers["X-Checks-Not-Run"] == "none selected"


def test_actions_md_states_the_scope(client, tmp_data):
    _validated(DUMP, scope={"semester": "Semester 1", "block": ""},
               counts={"courses_in_scope": 1, "courses_overall": 2})
    text = client.get(f"/dumps/{DUMP}/actions.md?status=").text
    assert "Scope: semester 1 - 1 of 2 courses" in text


def test_a_complete_result_has_no_notice(client, tmp_data):
    _validated(DUMP)
    text = client.get(f"/dumps/{DUMP}/actions.md?status=").text
    assert not text.startswith(">") and "partial" not in text


def test_validation_page_states_the_scope(client, tmp_data):
    _validated(DUMP, scope={"semester": "Semester 1", "block": ""},
               counts={"courses_in_scope": 1, "courses_overall": 2})
    html = client.get(f"/dumps/{DUMP}/validation").text
    assert "Scope: semester 1 - 1 of 2 courses" in html


def test_a_report_rejects_a_rule_that_is_not_selected(tmp_data, monkeypatch):
    _validated(DUMP)
    monkeypatch.setattr(config, "RULES", "R04,R05")
    with pytest.raises(SpecError, match=r"R06 is not selected"):
        validate_spec(ReportSpec(kind="checks", snapshot_a=DUMP,
                                 rules=frozenset({"R04", "R06"})))


def test_a_report_rejects_a_rule_that_was_not_run(tmp_data):
    _validated(DUMP, drop={"R06"})
    with pytest.raises(SpecError, match=rf"R06 was not run for snapshot {DUMP} - re-run validation"):
        validate_spec(ReportSpec(kind="checks", snapshot_a=DUMP,
                                 rules=frozenset({"R04", "R06"})))


def test_the_default_spec_follows_the_active_selection(tmp_data, monkeypatch):
    _validated(DUMP)
    monkeypatch.setattr(config, "RULES", "R04,R05")
    spec = ReportSpec(kind="checks", snapshot_a=DUMP)
    assert spec.rules <= {"R04", "R05"}
    validate_spec(spec)


def test_excluded_rules_line_separates_left_out_from_not_run(tmp_data):
    _validated(DUMP, drop={"R06"})
    spec = ReportSpec(kind="checks", snapshot_a=DUMP,
                      rules=frozenset({"R04", "R05", "R07"}))
    meta = dict(build.build(spec).meta)
    line = meta["Excluded rules"]
    assert "left out by you:" in line and "R12" in line
    assert "not run for this snapshot: R06" in line
    assert "R06" not in line.split("not run")[0]


def test_checks_report_states_the_scope_and_includes_scope_notes_by_default(tmp_data):
    assert ReportSpec(kind="checks", snapshot_a="x").include_scope_notes is True
    _validated(DUMP, scope={"semester": "Semester 1", "block": ""},
               counts={"courses_in_scope": 1, "courses_overall": 2})
    meta = dict(build.build(ReportSpec(kind="checks", snapshot_a=DUMP)).meta)
    assert meta["Scope"] == "semester 1 - 1 of 2 courses"


def _programme_rows(**spec_kw):
    from builders import ModelBuilder
    b = ModelBuilder()
    b.ilo("771", "ILO-1", goal_ids=["99001"])
    b.goal("99001", "A-1", "Explain", ilos=["771"])
    b.goal("99002", "A-2", "Assessed, declared by no course", ilos=["771"])
    b.goal("99003", "A-3", "Referenced by nothing", ilos=["771"])
    b.course("201", "Course Alpha", goals=["99001"], course_code="DEMO-01")
    b.assessment("301", "Exam", "201", weight="100", goals=["99001", "99002"])
    dump = write_dump(DUMP, b.build())
    dump.write_validation(run_validation(dump))
    doc = build.build(ReportSpec(kind="checks", snapshot_a=DUMP,
                                 rules=frozenset({"R12"}), **spec_kw))
    section = next((s for s in doc.sections if s.key == "programme"), None)
    return [(r.cells[0], r.status) for r in section.rows] if section else [], doc


def test_programme_level_rows_follow_the_verdict_filter(tmp_data):
    everything, _ = _programme_rows(
        include_verdicts=frozenset({"fail", "warn", "manual", "pass", "na", "error"}))
    assert ("R12", "fail") in everything and ("R12", "manual") in everything
    only_fail, _ = _programme_rows(include_verdicts=frozenset({"fail"}))
    assert only_fail and {status for _rule, status in only_fail} == {"fail"}


def test_turning_scope_notes_off_never_drops_a_finding(tmp_data):
    rows, _ = _programme_rows(
        include_scope_notes=False,
        include_verdicts=frozenset({"fail", "warn", "manual", "pass", "na", "error"}))
    assert ("R12", "fail") in rows
    assert ("R12", "manual") not in rows


def test_courses_line_counts_the_courses_the_snapshot_holds(tmp_data):
    _validated(DUMP)
    spec = ReportSpec(kind="checks", snapshot_a=DUMP,
                      course_codes=("DEMO-01", "NOT-IN-THIS-SNAPSHOT"))
    assert dict(build.build(spec).meta)["Courses"] == "1"


def test_diff_report_flags_a_narrowed_side(tmp_data):
    _validated(DUMP, scope={"semester": "Semester 1", "block": ""},
               counts={"courses_in_scope": 1, "courses_overall": 2})
    _validated(DUMP_B)
    meta = dict(build.build(ReportSpec(kind="diff", snapshot_a=DUMP,
                                       snapshot_b=DUMP_B)).meta)
    assert "course lists may differ" in meta["Scope A"]
    assert "Scope B" not in meta


def test_compare_and_course_diff_warn_about_a_narrowed_side(client, tmp_data):
    _validated(DUMP, scope={"semester": "Semester 1", "block": ""},
               counts={"courses_in_scope": 1, "courses_overall": 2})
    _validated(DUMP_B)
    html = client.get(f"/compare?a={DUMP}&b={DUMP_B}").text
    assert "Snapshot A is scope-narrowed" in html and "course lists may differ" in html
    assert "Snapshot B is scope-narrowed" not in html
    html = client.get(f"/courses/DEMO-01/diff?a={DUMP}&b={DUMP_B}").text
    assert "Snapshot A is scope-narrowed" in html


def test_compare_of_whole_captures_has_no_scope_warning(client, tmp_data):
    _validated(DUMP)
    _validated(DUMP_B)
    assert "scope-narrowed" not in client.get(f"/compare?a={DUMP}&b={DUMP_B}").text


def test_courses_headline_says_not_validated_when_nothing_was(client, tmp_data):
    write_dump(DUMP, model=small_model_dict(), manifest=_manifest(DUMP))
    html = client.get("/courses").text
    assert "not validated" in html
    assert "still have something open" not in html and "still has something open" not in html


def test_courses_headline_counts_open_courses_once_validated(client, tmp_data):
    _validated(DUMP)
    html = client.get("/courses").text
    assert "something open" in html and "not validated (" not in html


@pytest.mark.parametrize("bad", ["fail\n# pwned", "[x](http://evil.example)",
                                 "<script>alert(1)</script>", "FAIL", "x" * 500])
def test_actions_md_rejects_a_status_outside_the_vocabulary(client, tmp_data, bad):
    _validated(DUMP)
    r = client.get(f"/dumps/{DUMP}/actions.md", params={"status": bad})
    assert r.status_code == 400
    assert "text/markdown" not in r.headers["content-type"]


def test_actions_md_accepts_every_engine_status_and_empty(client, tmp_data):
    from app.validation.engine import STATUSES
    _validated(DUMP)
    for status in (*STATUSES, ""):
        r = client.get(f"/dumps/{DUMP}/actions.md", params={"status": status})
        assert r.status_code == 200, status


def test_actions_md_escapes_snapshot_text_in_the_coverage_notice(client, tmp_data):
    _validated(DUMP, scope={"semester": "<b>x</b> [l](http://evil.example)", "block": ""},
               counts={"courses_in_scope": 1, "courses_overall": 2})
    text = client.get(f"/dumps/{DUMP}/actions.md", params={"status": ""}).text
    first = text.splitlines()[0]
    assert first.startswith("> ")
    assert "<b>" not in first and "[l]" not in first
    assert "\\<b\\>" in first
