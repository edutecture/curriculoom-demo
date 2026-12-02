from __future__ import annotations

import json
from pathlib import Path

from app.report import (assessments_per_ilo, cilo_ilo_matrix, courses_view,
                        ilo_course_coverage)
from builders import ModelBuilder, record_of

PROJECT_ROOT = Path(__file__).resolve().parents[1]
FIXTURE_DUMP_ID = "20260101T000000Z__programme-1000__demo"


def _finding(rule_id, status, scope, scope_name="", message="", evidence=None):
    return {"rule_id": rule_id, "status": status, "scope": scope,
            "scope_name": scope_name, "message": message,
            "evidence": evidence or {}}


def _report(*findings) -> dict:
    rules: dict[str, dict] = {}
    for f in findings:
        rid = f["rule_id"]
        rules.setdefault(rid, {"id": rid, "title": f"Title {rid}", "findings": []})
        rules[rid]["findings"].append(f)
    return {"rules": list(rules.values()), "summary": {}}


def _two_course_model() -> dict:
    b = ModelBuilder()
    b.ilo("771", "ILO-1")
    b.goal("99001", "G1", "Explain X", ilos=["771"])
    b.goal("99002", "G2", "Apply Y", ilos=["771"])
    b.goal("99003", "G3", "Shared goal", ilos=["771"])
    b.course("201", "Course Alpha", course_code="DEMO-01", goals=["99001", "99003"])
    b.course("202", "Course Beta", course_code="DEMO-02", goals=["99002", "99003"])
    b.assessment("301", "Exam Alpha", "201", goals=["99001"])
    b.assessment("302", "Exam Beta", "202", goals=["99002"])
    return b.build()


def test_courses_view_attributes_each_scope_to_the_right_course():
    model = _two_course_model()
    report = _report(
        _finding("R07", "warn", "course:201", "Course Alpha"),
        _finding("R06", "fail", "assessment:301", "Exam Alpha"),
        _finding("R12", "pass", "assessment:302", "Exam Beta"),
        _finding("R04", "fail", "goal:99001", "G1"),
        _finding("R04", "warn", "goal:99003", "G3"),
        _finding("R05", "warn", "programme", "Test Programme"),
        _finding("R12", "fail", "goal:99999", "ghost"),
    )
    view = courses_view(model, report)
    by_course = {c["course_id"]: c for c in view["courses"]}

    assert set(by_course) == {"201", "202"}
    assert by_course["201"]["code"] == "DEMO-01"

    alpha_scopes = sorted(f["scope"] for f in by_course["201"]["findings"])
    assert alpha_scopes == ["assessment:301", "course:201", "goal:99001", "goal:99003"]
    beta_scopes = sorted(f["scope"] for f in by_course["202"]["findings"])
    assert beta_scopes == ["assessment:302", "goal:99003"]

    shared = [f for f in by_course["201"]["findings"] if f["scope"] == "goal:99003"]
    assert len(shared) == 1

    un_scopes = sorted(f["scope"] for f in view["unattributed"])
    assert un_scopes == ["goal:99999", "programme"]


def test_courses_view_rollup_and_accounting():
    model = _two_course_model()
    report = _report(
        _finding("R07", "warn", "course:201"),
        _finding("R06", "fail", "assessment:301"),
        _finding("R12", "pass", "assessment:302"),
        _finding("R04", "warn", "goal:99003"),
    )
    view = courses_view(model, report)
    by_course = {c["course_id"]: c for c in view["courses"]}

    assert by_course["201"]["worst"] == "fail"
    assert by_course["201"]["by_status"] == {"warn": 2, "fail": 1}
    assert by_course["202"]["worst"] == "warn"
    assert by_course["202"]["by_status"] == {"pass": 1, "warn": 1}

    total = sum(len(r["findings"]) for r in report["rules"])
    attributed = sum(len(c["findings"]) for c in view["courses"])
    unattributed = len(view["unattributed"])
    assert total == 4
    assert attributed == 5
    assert unattributed == 0
    assert attributed + unattributed == total + 1


def test_courses_view_is_json_serialisable():
    model = _two_course_model()
    view = courses_view(model, _report(_finding("R07", "warn", "course:201")))
    json.dumps(view)


def test_cilo_ilo_matrix_rows_cols_cells_and_flags():
    b = ModelBuilder()
    b.ilo("771", "ILO-1", "First ILO")
    b.ilo("772", "ILO-2", "Second ILO")
    b.goal("99001", "G1", "Goal one", ilos=["771", "999"])
    b.goal("99002", "G2", "Goal two", ilos=["772"])
    b.goal("99003", "G3", "Goal three", ilos=[])
    b.course("201", "Course Alpha", goals=["99001", "99002", "99003"])
    b.assessment("301", "A1", "201", goals=["99001", "99003"])
    course = record_of(b.build(), "201")
    model = b.model

    m = cilo_ilo_matrix(model, course)
    rows = {r["goal_id"]: r for r in m["rows"]}
    assert [r["goal_id"] for r in m["rows"]] == ["99001", "99002", "99003"]
    assert [c["ilo_id"] for c in m["cols"]] == ["771", "772"]
    assert m["orphan_ilo_ids"] == ["999"]

    assert m["couples"]("99001", "771") is True
    assert m["couples"]("99001", "772") is False
    assert m["couples"]("99002", "772") is True

    assert rows["99001"]["missing_ilo_ids"] == ["999"]
    assert rows["99001"]["uncoupled"] is False
    assert rows["99001"]["assessed_by"] == ["A1"]
    assert rows["99002"]["unassessed"] is True
    assert rows["99003"]["uncoupled"] is True
    assert rows["99003"]["assessed_by"] == ["A1"]

    json.dumps({k: v for k, v in m.items() if k != "couples"})


def test_cilo_ilo_matrix_empty_when_course_has_no_goals():
    b = ModelBuilder()
    b.course("201", "No goals")
    course = record_of(b.build(), "201")
    m = cilo_ilo_matrix(b.model, course)
    assert m["rows"] == [] and m["cols"] == [] and m["orphan_ilo_ids"] == []


FIXTURE_MODEL = (PROJECT_ROOT / "tests" / "fixtures" / "dumps"
                 / FIXTURE_DUMP_ID / "model.json")


def _demo_model() -> dict:
    from app.store.archive import Dump
    return Dump(Path(FIXTURE_MODEL).parent).model()


def test_assessments_per_ilo_on_demo_fixtures():
    m = assessments_per_ilo(_demo_model())
    assert [c["header"] for c in m["columns"]] == ["ILO-1", "ILO-2"]
    assert m["rows"] == [
        {"purpose": "formative", "counts": [0, 0]},
        {"purpose": "summative", "counts": [0, 0]},
        {"purpose": "unspecified", "counts": [3, 1]},
    ]
    json.dumps(m)


def test_ilo_course_coverage_on_demo_fixtures():
    m = ilo_course_coverage(_demo_model())
    assert [c["header"] for c in m["columns"]] == ["ILO-1", "ILO-2"]
    assert [(r["code"], r["name"], r["cells"]) for r in m["rows"]] == [
        ("DEMO-01", "Foundations of Demo Studies", ["TRUE", "FALSE"]),
        ("DEMO-02", "Demo Research Methods", ["FALSE", "TRUE"]),
        ("DEMO-03", "Demo Capstone Project", ["TRUE", "FALSE"]),
    ]
    json.dumps(m)


def test_assessments_per_ilo_splits_by_function_and_falls_back():
    b = ModelBuilder()
    b.ilo("801", "1")
    b.ilo("802", "")
    b.goal("601", "G1", ilos=["801", "999"])
    b.goal("602", "G2", ilos=["801", "802"])
    b.course("11", "Course A", course_code="C1", goals=["601"])
    b.assessment("21", "Exam", "11", function="Summative", goals=["601"])
    b.assessment("22", "Quiz", "11", function="Formative", goals=["602"])
    b.assessment("23", "Weird", "11", function="Diagnostic", goals=["602"])
    b.assessment("24", "Unset", "11", goals=["602"])
    model = b.build()
    m = assessments_per_ilo(model)
    assert [c["header"] for c in m["columns"]] == ["ILO-1", "ILO-2"]
    assert m["rows"] == [
        {"purpose": "formative", "counts": [1, 1]},
        {"purpose": "summative", "counts": [1, 0]},
        {"purpose": "unspecified", "counts": [2, 2]},
    ]


def test_assessments_per_ilo_counts_each_assessment_once_per_ilo():
    b = ModelBuilder()
    b.ilo("801", "ILO-1")
    b.goal("601", "G1", ilos=["801"])
    b.goal("602", "G2", ilos=["801"])
    b.course("11", "Course A", course_code="C1", goals=["601", "602"])
    b.assessment("21", "Exam", "11", function="Summative",
                 goals=["601", "602"])
    m = assessments_per_ilo(b.build())
    assert m["rows"] == [
        {"purpose": "formative", "counts": [0]},
        {"purpose": "summative", "counts": [1]},
    ]


def test_assessments_per_ilo_keeps_zero_function_rows():
    b = ModelBuilder()
    b.ilo("801", "ILO-1")
    b.goal("601", "G1", ilos=["801"])
    b.course("11", "Course A", course_code="C1", goals=["601"])
    m = assessments_per_ilo(b.build())
    assert m["rows"] == [
        {"purpose": "formative", "counts": [0]},
        {"purpose": "summative", "counts": [0]},
    ]


def test_ilo_course_coverage_empty_model_is_all_false_headers_only():
    b = ModelBuilder()
    model = b.build()
    m = ilo_course_coverage(model)
    assert m["columns"] == [] and m["rows"] == []
    m2 = assessments_per_ilo(model)
    assert m2 == {"columns": [], "rows": [
        {"purpose": "formative", "counts": []},
        {"purpose": "summative", "counts": []},
    ]}
