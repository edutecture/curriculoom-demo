from __future__ import annotations

from app import diff
from app.validation.context import ModelContext
from builders import ModelBuilder


def _model(**assessment) -> dict:
    b = ModelBuilder()
    b.goal("99001", "DEMO-99-1", "Explain")
    b.goal("99002", "DEMO-99-2", "Apply")
    b.course("201", "Course Alpha", course_code="DEMO-99", goals=["99001", "99002"])
    base = dict(weight="40", implementation="Individual", mandatory="Yes",
                resit="Yes", min_grade="50", function="Summative",
                goals=["99001", "99002"])
    base.update(assessment)
    b.assessment("301", "Exam", "201", **base)
    return b.build()


def _adiff(model_a: dict, model_b: dict) -> list[dict]:
    ca, cb = ModelContext(model_a), ModelContext(model_b)
    return diff._diff_assessments(ca, diff.find_course(model_a, "DEMO-99"),
                                  cb, diff.find_course(model_b, "DEMO-99"))


def test_the_tracked_fields_carry_the_course_page_labels():
    out = _adiff(_model(), _model(weight="60"))
    assert [f["field"] for f in out[0]["fields"]] == [
        "weight %", "examination form", "implementation", "purpose",
        "mandatory for final grade",
        "re-sit / improvement", "minimum grade", "assessed goals"]


def test_a_changed_resit_min_grade_or_function_is_visible():
    for kw, label in ((dict(resit="No"), "re-sit / improvement"),
                      (dict(min_grade="60"), "minimum grade"),
                      (dict(function="Formative"), "purpose")):
        out = _adiff(_model(), _model(**kw))
        assert len(out) == 1 and out[0]["status"] == "changed", kw
        changed = [f["field"] for f in out[0]["fields"] if f["changed"]]
        assert changed == [label]


def test_reshuffled_assessed_goals_are_not_a_change():
    out = _adiff(_model(goals=["99001", "99002"]), _model(goals=["99002", "99001"]))
    assert out == []


def test_a_different_goal_set_still_is_a_change():
    out = _adiff(_model(goals=["99001", "99002"]), _model(goals=["99001"]))
    assert len(out) == 1
    goals = next(f for f in out[0]["fields"] if f["field"] == "assessed goals")
    assert goals["changed"] is True


def test_value_pair_set_like_is_order_independent():
    ma, mb = _model(goals=["99001", "99002"]), _model(goals=["99002", "99001"])
    ca, cb = ModelContext(ma), ModelContext(mb)
    ia, ib = ca.record("301"), cb.record("301")
    av, bv = diff.value_pair(ca, ia, cb, ib, "goals_covered", set_like=True)
    assert av == bv
    av2, bv2 = diff.value_pair(ca, ia, cb, ib, "goals_covered")
    assert av2 != bv2
