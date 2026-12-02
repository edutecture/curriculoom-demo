from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from builders import ModelBuilder
from conftest import write_dump
from app.validation.engine import run_validation


@pytest.fixture
def client(tmp_data):
    from app.main import app
    return TestClient(app)


def _manifest(ay: str, dump_id: str) -> dict:
    return {
        "schema_version": 1, "dump_id": dump_id, "programme_id": "100", "label": "s",
        "started_at": "2026-09-14T00:00:00+00:00",
        "finished_at": "2026-09-14T00:00:30+00:00", "status": "complete",
        "source_user": {"name": "T", "email": "t@example.org"}, "academic_year": ay,
        "programme": {"id": "100", "name": "Test Programme"},
        "curricula": [{"curriculum_ref": "90412"}],
        "counts": {}, "requests": [], "errors": [],
    }


def _model(code: str = "DEMO-01") -> dict:
    b = ModelBuilder()
    b.ilo("771", "ILO-1", "d", goal_ids=["99001"])
    b.goal("99001", "A-1", "d", ilos=["771"])
    b.course("201", "Only Course", goals=["99001"], course_code=code)
    b.assessment("301", "Exam", "201", weight="100", implementation="Individual",
                 mandatory="Yes", resit="Yes", a_type="Sit-down exam",
                 goals=["99001"])
    return b.build()


SNAP_2526 = "20270101T000000Z__programme-100__ay2526"
SNAP_2627 = "20260101T000000Z__programme-100__ay2627"


def _seed_two_years():
    a = write_dump(SNAP_2526, model=_model(), manifest=_manifest("2025-2026", SNAP_2526))
    a.write_validation(run_validation(a))
    b = write_dump(SNAP_2627, model=_model(), manifest=_manifest("2026-2027", SNAP_2627))
    b.write_validation(run_validation(b))


def test_prev_year_label_is_arithmetic_and_admits_defeat(tmp_data):
    from app.web.views.findings import _prev_year_label
    assert _prev_year_label("2026-2027") == "2025-2026"
    assert _prev_year_label("DS27") == ""
    assert _prev_year_label("") == ""


def test_prior_year_is_selected_by_academic_year_not_by_capture_order(tmp_data):
    _seed_two_years()
    from app.web.views.findings import _prev_year_verdicts
    verdicts = _prev_year_verdicts("DEMO-01", "2026-2027")
    assert verdicts is not None
    assert verdicts, "the prior year's findings were not read"
    assert all(isinstance(k, tuple) and len(k) == 2 for k in verdicts)
    assert all(v in ("pass", "fail", "warn", "manual", "na", "error")
               for v in verdicts.values())


def test_no_prior_year_returns_none_not_an_empty_dict(tmp_data):
    _seed_two_years()
    from app.web.views.findings import _prev_year_verdicts
    assert _prev_year_verdicts("DEMO-01", "2025-2026") is None
    assert _prev_year_verdicts("DEMO-01", "DS27") is None
    assert _prev_year_verdicts("NOPE", "2026-2027") is None


def test_colliding_finding_keys_roll_up_worst_first(tmp_data):
    hand_written = {
        "schema_version": 2, "dump_id": SNAP_2526, "tool_version": "test",
        "run_at": "2026-01-01T00:00:00+00:00",
        "programme": {"id": "100", "name": "Test Programme"},
        "rules": [{
            "id": "R06", "title": "First rule", "checklist": "check 1",
            "description": "d", "status": "fail",
            "counts": {"pass": 1, "fail": 1},
            "findings": [
                {"rule_id": "R06", "status": "pass", "scope": "course:201",
                 "scope_name": "Only Course", "message": "ok", "evidence": {}},
                {"rule_id": "R06", "status": "fail", "scope": "course:201",
                 "scope_name": "Only Course", "message": "bad", "evidence": {}},
            ],
        }],
        "summary": {"pass": 1, "fail": 1, "rules_run": 1, "findings": 2,
                    "worst": "fail"},
    }
    write_dump(SNAP_2526, model=_model(),
               manifest=_manifest("2025-2026", SNAP_2526),
               validation=hand_written)
    b = write_dump(SNAP_2627, model=_model(),
                   manifest=_manifest("2026-2027", SNAP_2627))
    b.write_validation(run_validation(b))

    from app.web.views.findings import _prev_year_verdicts
    verdicts = _prev_year_verdicts("DEMO-01", "2026-2027")
    assert verdicts is not None
    assert verdicts[("R06", "")] == "fail"


def test_prior_snapshot_without_a_validation_report_is_none(tmp_data):
    write_dump(SNAP_2526, model=_model(), manifest=_manifest("2025-2026", SNAP_2526))
    b = write_dump(SNAP_2627, model=_model(), manifest=_manifest("2026-2027", SNAP_2627))
    b.write_validation(run_validation(b))
    from app.web.views.findings import _prev_year_verdicts
    assert _prev_year_verdicts("DEMO-01", "2026-2027") is None


def test_findings_carry_prev_status_from_the_lookup(tmp_data):
    from app.web.views.courses import _course_findings_by_rule
    findings = [{"rule_id": "R06", "rule_title": "One", "status": "warn",
                 "scope": "course:201", "scope_name": "Only Course",
                 "message": "m", "evidence": {}},
                {"rule_id": "R07", "rule_title": "Two", "status": "warn",
                 "scope": "course:201", "scope_name": "Only Course",
                 "message": "m", "evidence": {}}]
    groups = _course_findings_by_rule(findings, {"201": "course"},
                                      prev_verdicts={("R06", ""): "fail"})
    by_rule = {g["rule_id"]: g for g in groups}
    assert by_rule["R06"]["findings"][0]["prev_status"] == "fail"
    assert by_rule["R07"]["findings"][0]["prev_status"] == ""


def test_prev_status_defaults_to_empty_without_a_lookup(tmp_data):
    from app.web.views.courses import _course_findings_by_rule
    findings = [{"rule_id": "R06", "rule_title": "One", "status": "warn",
                 "scope": "course:201", "scope_name": "Only Course",
                 "message": "m", "evidence": {}}]
    groups = _course_findings_by_rule(findings, {"201": "course"})
    assert groups[0]["findings"][0]["prev_status"] == ""


def test_course_page_shows_prev_verdict_beside_this_years_status(client, tmp_data):
    _seed_two_years()
    r = client.get("/courses/DEMO-01?ay=2026-2027")
    assert r.status_code == 200
    assert "Prev&nbsp;verdict" in r.text
    assert "Prev&nbsp;yr" in r.text
    assert "no prior snapshot" not in r.text
    assert "answer different questions" in r.text


def test_course_page_says_no_prior_snapshot_when_there_is_none(client, tmp_data):
    _seed_two_years()
    r = client.get("/courses/DEMO-01?ay=2025-2026")
    assert r.status_code == 200
    assert "Prev&nbsp;verdict" in r.text
    assert "no prior snapshot" in r.text
    assert "new this year" not in r.text


def test_course_page_marks_a_finding_absent_last_year_as_new(client, tmp_data):
    prior = {
        "schema_version": 2, "dump_id": SNAP_2526, "tool_version": "test",
        "run_at": "2026-01-01T00:00:00+00:00",
        "programme": {"id": "100", "name": "Test Programme"},
        "rules": [{"id": "R05", "title": "Unrelated rule", "checklist": "",
                   "description": "d", "status": "pass", "counts": {"pass": 1},
                   "findings": [{"rule_id": "R05", "status": "pass",
                                 "scope": "course:201",
                                 "scope_name": "Only Course",
                                 "message": "ok", "evidence": {}}]}],
        "summary": {"pass": 1, "rules_run": 1, "findings": 1, "worst": "pass"},
    }
    write_dump(SNAP_2526, model=_model(),
               manifest=_manifest("2025-2026", SNAP_2526), validation=prior)
    b = write_dump(SNAP_2627, model=_model(),
                   manifest=_manifest("2026-2027", SNAP_2627))
    b.write_validation(run_validation(b))

    r = client.get("/courses/DEMO-01?ay=2026-2027")
    assert r.status_code == 200
    assert "new this year" in r.text
    assert "no prior snapshot" not in r.text


def test_json_twin_reports_the_previous_year(client, tmp_data, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "API_TOKEN", "t0ken", raising=False)
    _seed_two_years()
    r = client.get("/api/v1/courses/DEMO-01",
                   headers={"Authorization": "Bearer t0ken"})
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["previous_academic_year"] == "2025-2026"
    assert data["has_previous_snapshot"] is True
    findings = [f for g in data["findings_by_rule"] for f in g["findings"]]
    assert findings, "the JSON twin returned no findings to annotate"
    assert all("prev_status" in f for f in findings)
