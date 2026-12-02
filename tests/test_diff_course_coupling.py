from __future__ import annotations


from app import diff as diffmod
from app.validation.context import ModelContext
from test_reports_build_diff import demo_data  # noqa: F401
from builders import assemble_model, curricula_of, goal_row, ilo_row, values_of


def _model(courses, goals, ilos, assessments=()):
    return assemble_model(courses, assessments, goals, ilos)


def _course(cid, code, goal_ids):
    return {"id": cid, "name": f"Course {code}",
            "fields": {"course_code": {"type": "short-text", "value": code},
                       "course_goals": {"type": "goal-link",
                                       "goal_ids": list(goal_ids)}}}


def _goal(gid, abbr, ilo_ids=()):
    return goal_row(gid, {"abbreviation": abbr}, ilo_ids, referenced_by_ids=[])


def _ilo(iid, abbr):
    return ilo_row(iid, {"abbreviation": abbr})


def _assessment(aid, name, goal_ids):
    return {"id": aid, "name": name,
            "fields": {"goals_covered": {"type": "goal-link",
                                          "goal_ids": list(goal_ids)}}}


def _pair(model_a, model_b, code="DEMO-99X"):
    ctx_a, ctx_b = ModelContext(model_a), ModelContext(model_b)
    return (ctx_a, diffmod.find_course(model_a, code),
            ctx_b, diffmod.find_course(model_b, code))


def _coupling(model_a, model_b, code="DEMO-99X"):
    return diffmod.course_coupling_diff(*_pair(model_a, model_b, code))


def _goals_row(out, label):
    return next(r for r in out["goals"]["rows"] if r["label"] == label)


def _assess_row(out, label):
    return next(r for r in out["assessments"]["rows"] if r["label"] == label)


def test_same_coupling_with_fresh_ids_is_unchanged():
    a = _model([_course("900001", "DEMO-99X", ["900010", "900011"])],
               {"900010": _goal("900010", "G-1", ["900100"]),
                "900011": _goal("900011", "G-2", ["900100", "900101"])},
               {"900100": _ilo("900100", "ILO-1"), "900101": _ilo("900101", "ILO-2")})
    b = _model([_course("900009", "DEMO-99X", ["900020", "900021"])],
               {"900020": _goal("900020", "G-1", ["900200"]),
                "900021": _goal("900021", "G-2", ["900200", "900201"])},
               {"900200": _ilo("900200", "ILO-1"), "900201": _ilo("900201", "ILO-2")})
    out = _coupling(a, b)
    assert [(r["label"], r["status"]) for r in out["goals"]["rows"]] == [
        ("G-1", "unchanged"), ("G-2", "unchanged")]
    assert out["goals"]["columns"] == ["ILO-1", "ILO-2"]
    assert _goals_row(out, "G-1")["cells"] == {"ILO-1": "coupled",
                                               "ILO-2": ""}
    assert _goals_row(out, "G-2")["cells"] == {"ILO-1": "coupled",
                                               "ILO-2": "coupled"}


def test_another_programmes_ilo_with_the_same_code_is_its_own_column():
    def model(ilo_id: str) -> dict:
        goal = _goal("900010", "G-1", [ilo_id])
        values_of(goal)["curriculum_ref"] = "900001"
        own, foreign = _ilo("900100", "ILO-1"), _ilo("900900", "ILO-1")
        values_of(own)["curriculum_ref"] = "900001"
        values_of(foreign)["curriculum_ref"] = "900002"
        m = _model([_course("900001", "DEMO-99X", ["900010"])], {"900010": goal},
                   {"900100": own, "900900": foreign})
        curricula_of(m).update({
            "900001": {"name": "Demo Studies 2025-2026", "description": "Demo Studies"},
            "900002": {"name": "Other Studies 2025-2026", "description": "Other Studies"}})
        return m

    out = _coupling(model("900100"), model("900900"))
    assert out["goals"]["columns"] == ["ILO-1 (Other Studies)", "ILO-1"]
    assert _goals_row(out, "G-1")["cells"] == {"ILO-1 (Other Studies)": "added",
                                               "ILO-1": "removed"}
    links = diffmod.ilo_coupling_diff(*_pair(model("900100"), model("900900")))
    assert links["counts"]["changed"] == 1


def test_added_goal_reads_as_added_and_keeps_its_couplings():
    a = _model([_course("900001", "DEMO-99X", ["900010"])],
               {"900010": _goal("900010", "G-1", ["900100"])},
               {"900100": _ilo("900100", "ILO-1")})
    b = _model([_course("900009", "DEMO-99X", ["900020", "900021"])],
               {"900020": _goal("900020", "G-1", ["900200"]),
                "900021": _goal("900021", "G-9", ["900200"])},
               {"900200": _ilo("900200", "ILO-1")})
    out = _coupling(a, b)
    added = _goals_row(out, "G-9")
    assert added["status"] == "added"
    assert added["cells"] == {"ILO-1": "added"}


def test_removed_goal_reads_as_removed_and_keeps_its_couplings():
    a = _model([_course("900001", "DEMO-99X", ["900010", "900011"])],
               {"900010": _goal("900010", "G-1", ["900100"]),
                "900011": _goal("900011", "G-2", ["900100"])},
               {"900100": _ilo("900100", "ILO-1")})
    b = _model([_course("900009", "DEMO-99X", ["900020"])],
               {"900020": _goal("900020", "G-1", ["900200"])},
               {"900200": _ilo("900200", "ILO-1")})
    out = _coupling(a, b)
    removed = _goals_row(out, "G-2")
    assert removed["status"] == "removed"
    assert removed["cells"] == {"ILO-1": "removed"}


def test_coupling_changes_on_a_surviving_goal_are_marked_per_cell():
    a = _model([_course("900001", "DEMO-99X", ["900010"])],
               {"900010": _goal("900010", "G-1", ["900100", "900101"])},
               {"900100": _ilo("900100", "ILO-1"), "900101": _ilo("900101", "ILO-2")})
    b = _model([_course("900009", "DEMO-99X", ["900020"])],
               {"900020": _goal("900020", "G-1", ["900200", "900202"])},
               {"900200": _ilo("900200", "ILO-1"), "900202": _ilo("900202", "ILO-3")})
    out = _coupling(a, b)
    assert out["goals"]["columns"] == ["ILO-1", "ILO-3", "ILO-2"]
    assert _goals_row(out, "G-1")["cells"] == {
        "ILO-1": "coupled", "ILO-3": "added", "ILO-2": "removed"}


def test_b_order_first_and_a_only_goal_appended():
    a = _model([_course("900001", "DEMO-99X", ["900010", "900011", "900012"])],
               {"900010": _goal("900010", "G-9"), "900011": _goal("900011", "G-1"),
                "900012": _goal("900012", "G-5")},
               {})
    b = _model([_course("900009", "DEMO-99X", ["900020", "900021"])],
               {"900020": _goal("900020", "G-3"), "900021": _goal("900021", "G-1")}, {})
    out = _coupling(a, b)
    assert [r["label"] for r in out["goals"]["rows"]] == [
        "G-3", "G-1", "G-9", "G-5"]


def test_assessments_match_by_name_and_mark_assessed_goals():
    a = _model([_course("900001", "DEMO-99X", ["900010", "900011"])],
               {"900010": _goal("900010", "G-1"), "900011": _goal("900011", "G-2")}, {},
               assessments=[_assessment("900050", "Exam", ["900010"])])
    b = _model([_course("900009", "DEMO-99X", ["900020", "900021"])],
               {"900020": _goal("900020", "G-1"), "900021": _goal("900021", "G-2")}, {},
               assessments=[_assessment("900060", "Exam", ["900020"]),
                            _assessment("900061", "Quiz", ["900020", "900021"])])
    out = _coupling(a, b)
    assert out["assessments"]["columns"] == ["G-1", "G-2"]
    exam = _assess_row(out, "Exam")
    assert exam["status"] == "unchanged"
    assert exam["cells"] == {"G-1": "coupled", "G-2": ""}
    quiz = _assess_row(out, "Quiz")
    assert quiz["status"] == "added"
    assert quiz["cells"] == {"G-1": "added", "G-2": "added"}


def test_removed_assessment_keeps_its_assessed_goals_as_removed():
    a = _model([_course("900001", "DEMO-99X", ["900010"])],
               {"900010": _goal("900010", "G-1")}, {},
               assessments=[_assessment("900050", "Old exam", ["900010"])])
    b = _model([_course("900009", "DEMO-99X", ["900020"])],
               {"900020": _goal("900020", "G-1")}, {})
    out = _coupling(a, b)
    row = _assess_row(out, "Old exam")
    assert row["status"] == "removed"
    assert row["cells"] == {"G-1": "removed"}


def test_assessment_dropping_a_goal_is_marked_per_cell():
    a = _model([_course("900001", "DEMO-99X", ["900010", "900011"])],
               {"900010": _goal("900010", "G-1"), "900011": _goal("900011", "G-2")}, {},
               assessments=[_assessment("900050", "Exam", ["900010", "900011"])])
    b = _model([_course("900009", "DEMO-99X", ["900020", "900021"])],
               {"900020": _goal("900020", "G-1"), "900021": _goal("900021", "G-2")}, {},
               assessments=[_assessment("900060", "Exam", ["900020"])])
    out = _coupling(a, b)
    assert _assess_row(out, "Exam")["cells"] == {"G-1": "coupled",
                                                 "G-2": "removed"}


def test_empty_domains_yield_empty_matrices_not_errors():
    a = _model([_course("900001", "DEMO-99X", [])], {}, {})
    b = _model([_course("900009", "DEMO-99X", [])], {}, {})
    out = _coupling(a, b)
    assert out["goals"]["rows"] == [] and out["goals"]["columns"] == []
    assert out["assessments"]["rows"] == []


def test_course_missing_on_one_side_still_yields_the_other_sides_matrix():
    a = _model([_course("900001", "DEMO-99X", ["900010"])],
               {"900010": _goal("900010", "G-1", ["900100"])},
               {"900100": _ilo("900100", "ILO-1")})
    other = _model([_course("900002", "OTHER", [])], {}, {})
    ctx_a, course_a, ctx_b, course_b = _pair(a, other)
    out = diffmod.course_coupling_diff(ctx_a, course_a, ctx_b, course_b)
    assert [r["label"] for r in out["goals"]["rows"]] == ["G-1"]
    assert out["goals"]["rows"][0]["status"] == "removed"
    assert out["goals"]["rows"][0]["cells"] == {"ILO-1": "removed"}


DEMO_Y1 = "20260101T000000Z__programme-1000__demo"
DEMO_Y2 = "20270101T000000Z__programme-1000__demo"


def test_course_diff_includes_the_coupling_matrices(demo_data):
    d = diffmod.course_diff("DEMO-01", DEMO_Y1, DEMO_Y2)
    coupling = d["coupling"]
    assert coupling["goals"]["columns"]
    assert all(r["status"] == "unchanged" for r in coupling["goals"]["rows"])
    assert all(r["status"] == "unchanged"
               for r in coupling["assessments"]["rows"])

