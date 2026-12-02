from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from conftest import small_model_dict, write_dump
from app.validation.engine import run_validation


@pytest.fixture
def client(tmp_data):
    from app.main import app
    return TestClient(app)


DUMP_ID = "20260601T000000Z__programme-100__allrules"


def _seed():
    d = write_dump(DUMP_ID, model=small_model_dict())
    d.write_validation(run_validation(d))
    return d


def test_silent_rules_get_an_unchecked_group_in_report_order():
    from app.web.views.courses import UNEVALUATED, _course_findings_by_rule
    findings = [{"rule_id": "R05", "rule_title": "Two", "status": "warn",
                 "scope": "course:201", "scope_name": "Course Alpha",
                 "message": "something", "evidence": {}}]
    all_rules = [{"id": "R04", "title": "One"},
                 {"id": "R05", "title": "Two"},
                 {"id": "R06", "title": "Three"}]
    groups = _course_findings_by_rule(findings, {"201": "course"}, all_rules=all_rules)

    assert [g["rule_id"] for g in groups] == ["R04", "R05", "R06"]
    assert [g["evaluated"] for g in groups] == [False, True, False]
    assert groups[0]["status"] == UNEVALUATED
    assert groups[0]["findings"] == []
    assert groups[0]["rule_title"] == "One"
    assert groups[1]["status"] == "warn"
    assert len(groups[1]["findings"]) == 1


def test_without_all_rules_the_behaviour_is_unchanged():
    from app.web.views.courses import _course_findings_by_rule
    findings = [{"rule_id": "R05", "rule_title": "Two", "status": "warn",
                 "scope": "course:201", "scope_name": "Course Alpha",
                 "message": "something", "evidence": {}}]
    groups = _course_findings_by_rule(findings, {"201": "course"})
    assert [g["rule_id"] for g in groups] == ["R05"]
    assert groups[0]["evaluated"] is True


def test_course_page_shows_a_card_for_every_rule_in_the_report(client, tmp_data):
    dump = _seed()
    report = dump.validation()
    rule_ids = [r["id"] for r in report["rules"]]
    from app.validation import selection
    assert rule_ids and len(rule_ids) >= len(selection.selected_ids())

    r = client.get("/courses/DEMO-01")
    assert r.status_code == 200
    for rid in rule_ids:
        assert f"{rid} —" in r.text, f"{rid} is missing from the course page"


def test_a_silent_rule_reads_as_not_evaluated_never_as_pass(client, tmp_data):
    dump = _seed()
    from app.report import courses_view
    from app.diff import find_course
    model = dump.model()
    course = find_course(model, "DEMO-01")
    cv = courses_view(model, dump.validation())
    entry = next(c for c in cv["courses"] if c["course_id"] == course["id"])
    with_findings = {f["rule_id"] for f in entry["findings"]}
    silent = [r["id"] for r in dump.validation()["rules"]
              if r["id"] not in with_findings]
    assert silent, "fixture no longer has a rule that says nothing about DEMO-01"

    r = client.get("/courses/DEMO-01")
    assert "not evaluated here" in r.text
    assert 'class="chip unchecked"' in r.text
    assert ("reports for the programme as a whole" in r.text
            or "is not a pass for it" in r.text)
    for rid in silent:
        assert f"{rid} —" in r.text
