from __future__ import annotations


import pytest

from app import diff as diffmod
from app.validation.context import ModelContext
from builders import assemble_model, goal_row, ilo_row


def _model(courses, goals, ilos, curricula=None):
    return assemble_model(courses, (), goals, ilos, curricula)


def _course(cid, code, goal_ids):
    return {
        "id": cid, "name": f"Course {code}",
        "fields": {
            "course_code": {"type": "short-text", "value": code},
            "course_goals": {"type": "goal-link",
                            "value": list(goal_ids)},
        },
    }


def _goal(gid, abbr, cid, ilo_ids, text="wording"):
    return goal_row(gid, {"abbreviation": abbr, "description_main": text,
                          "curriculum_ref": cid}, ilo_ids)


def _ilo(iid, abbr, cid, text="ilo wording"):
    return ilo_row(iid, {"abbreviation": abbr, "description_main": text,
                         "curriculum_ref": cid}, goal_ids=[])


def _pair(model_a, model_b, code="DEMO-99X"):
    ctx_a, ctx_b = ModelContext(model_a), ModelContext(model_b)
    return diffmod.ilo_coupling_diff(
        ctx_a, diffmod.find_course(model_a, code),
        ctx_b, diffmod.find_course(model_b, code))


def _ops(row):
    return {(e["abbr"], e["op"]) for e in row["ilos"]}


def _row(out, goal):
    return next(r for r in out["rows"] if r["goal"] == goal)


def test_ilos_pair_by_abbreviation_across_recreated_ids():
    a = _model([_course("900001", "DEMO-99X", ["900010"])],
               {"900010": _goal("900010", "DEMO-99X-1", "900061", ["900100", "900101"])},
               {"900100": _ilo("900100", "ILO-01", "900061"),
                "900101": _ilo("900101", "ILO-02", "900061")},
               {"900061": {"name": "Demo Studies 2024-2025",
                       "description": "Master in Demo Studies"}})
    b = _model([_course("900002", "DEMO-99X", ["900020"])],
               {"900020": _goal("900020", "DEMO-99X-1", "900075", ["900200", "900201"])},
               {"900200": _ilo("900200", "ILO-01", "900075"),
                "900201": _ilo("900201", "ILO-02", "900075")},
               {"900075": {"name": "Demo Studies 2025-2026",
                       "description": "Master in Demo Studies"}})
    out = _pair(a, b)
    assert out["counts"] == {"added": 0, "removed": 0, "changed": 0, "same": 1}
    assert _ops(_row(out, "DEMO-99X-1")) == {("ILO-01", "same"), ("ILO-02", "same")}


def test_added_and_removed_couplings_are_marked():
    a = _model([_course("900001", "DEMO-99X", ["900010"])],
               {"900010": _goal("900010", "DEMO-99X-1", "900061", ["900100"])},
               {"900100": _ilo("900100", "ILO-01", "900061")},
               {"900061": {"description": "Master in Demo Studies"}})
    b = _model([_course("900002", "DEMO-99X", ["900020"])],
               {"900020": _goal("900020", "DEMO-99X-1", "900075", ["900201"])},
               {"900201": _ilo("900201", "ILO-02", "900075")},
               {"900075": {"description": "Master in Demo Studies"}})
    out = _pair(a, b)
    row = _row(out, "DEMO-99X-1")
    assert row["status"] == "changed"
    assert _ops(row) == {("ILO-01", "del"), ("ILO-02", "ins")}
    assert out["counts"]["changed"] == 1


def test_added_and_removed_goals_read_as_such():
    a = _model([_course("900001", "DEMO-99X", ["900010"])],
               {"900010": _goal("900010", "DEMO-99X-1", "900061", ["900100"])},
               {"900100": _ilo("900100", "ILO-01", "900061")})
    b = _model([_course("900002", "DEMO-99X", ["900020"])],
               {"900020": _goal("900020", "DEMO-99X-2", "900061", ["900100"])},
               {"900100": _ilo("900100", "ILO-01", "900061")})
    out = _pair(a, b)
    gone, new = _row(out, "DEMO-99X-1"), _row(out, "DEMO-99X-2")
    assert (gone["status"], gone["in_a"], gone["in_b"]) == ("removed", True, False)
    assert (new["status"], new["in_a"], new["in_b"]) == ("added", False, True)
    assert _ops(gone) == {("ILO-01", "del")}
    assert _ops(new) == {("ILO-01", "ins")}
    assert out["counts"]["added"] == 1 and out["counts"]["removed"] == 1


def test_foreign_curriculum_ilo_is_flagged_and_never_joins_our_own():
    curricula = {"900061": {"name": "Demo Studies 2024-2025",
                        "description": "Master in Demo Studies"},
                 "900901": {"name": "ADS 2024-2025",
                        "description": "Applied Demo Studies"}}
    a = _model([_course("900001", "DEMO-99X", ["900010", "900011"])],
               {"900010": _goal("900010", "DEMO-99X-1", "900061", ["900100"]),
                "900011": _goal("900011", "DEMO-99X-2", "900061", ["900900"])},
               {"900100": _ilo("900100", "ILO-01", "900061"),
                "900900": _ilo("900900", "ILO-01", "900901")},
               curricula)
    out = _pair(a, a)
    own = _row(out, "DEMO-99X-1")["ilos"][0]
    foreign = _row(out, "DEMO-99X-2")["ilos"][0]
    assert own["foreign"] is False
    assert foreign["foreign"] is True
    assert "Applied Demo Studies" in foreign["curriculum"]
    assert own["key"] != foreign["key"]


def test_foreign_ilo_pairs_across_years_by_year_free_programme_name():
    a = _model([_course("900001", "DEMO-99X", ["900010", "900011"])],
               {"900010": _goal("900010", "DEMO-99X-1", "900061", ["900100"]),
                "900011": _goal("900011", "DEMO-99X-2", "900061", ["900900"])},
               {"900100": _ilo("900100", "ILO-01", "900061"),
                "900900": _ilo("900900", "ILO-01", "900901")},
               {"900061": {"name": "Demo Studies 2024-2025",
                       "description": "Master in Demo Studies"},
                "900901": {"name": "ADS 2024-2025",
                       "description": "Applied Demo Studies"}})
    b = _model([_course("900002", "DEMO-99X", ["900020", "900021"])],
               {"900020": _goal("900020", "DEMO-99X-1", "900075", ["900200"]),
                "900021": _goal("900021", "DEMO-99X-2", "900075", ["900901"])},
               {"900200": _ilo("900200", "ILO-01", "900075"),
                "900901": _ilo("900901", "ILO-01", "900902")},
               {"900075": {"name": "Demo Studies 2025-2026",
                       "description": "Master in Demo Studies"},
                "900902": {"name": "ADS 2025-2026",
                       "description": "Applied Demo Studies"}})
    out = _pair(a, b)
    assert _ops(_row(out, "DEMO-99X-2")) == {("ILO-01", "same")}
    assert out["counts"]["same"] == 2


def test_unresolvable_ilo_id_is_opaque_not_joined():
    a = _model([_course("900001", "DEMO-99X", ["900010"])],
               {"900010": _goal("900010", "DEMO-99X-1", "900061", ["900777"])}, {})
    b = _model([_course("900002", "DEMO-99X", ["900020"])],
               {"900020": _goal("900020", "DEMO-99X-1", "900075", ["900888"])}, {})
    out = _pair(a, b)
    assert out["any_opaque"] is True
    assert all(e["opaque"] for e in _row(out, "DEMO-99X-1")["ilos"])


def test_uncoupled_goal_is_reported_per_side():
    a = _model([_course("900001", "DEMO-99X", ["900010"])],
               {"900010": _goal("900010", "DEMO-99X-1", "900061", [])}, {})
    b = _model([_course("900002", "DEMO-99X", ["900020"])],
               {"900020": _goal("900020", "DEMO-99X-1", "900061", ["900100"])},
               {"900100": _ilo("900100", "ILO-01", "900061")})
    out = _pair(a, b)
    row = _row(out, "DEMO-99X-1")
    assert row["uncoupled_a"] is True and row["uncoupled_b"] is False
    assert _ops(row) == {("ILO-01", "ins")}


def test_natural_order_puts_ilo_10_after_ilo_9():
    ilos = {str(900100 + n): _ilo(str(900100 + n), f"ILO-{n:02d}" if False else f"ILO-{n}",
                               "900061") for n in (2, 9, 10)}
    a = _model([_course("900001", "DEMO-99X", ["900010"])],
               {"900010": _goal("900010", "DEMO-99X-1", "900061", ["900110", "900109", "900102"])}, ilos)
    out = _pair(a, a)
    assert [e["abbr"] for e in _row(out, "DEMO-99X-1")["ilos"]] == \
        ["ILO-2", "ILO-9", "ILO-10"]


@pytest.mark.parametrize("case", ["missing_course", "no_goals", "no_ilos", "empty"])
def test_degrades_to_empty_section(case):
    ilos = {"900100": _ilo("900100", "ILO-01", "900061")}
    if case == "empty":
        out = diffmod.ilo_coupling_diff(None, None, None, None)
        assert out["rows"] == []
        return
    a = _model([_course("900001", "DEMO-99X", [] if case == "no_goals" else ["900010"])],
               {"900010": _goal("900010", "DEMO-99X-1", "900061", ["900100"])},
               {} if case == "no_ilos" else ilos)
    code = "NOPE" if case == "missing_course" else "DEMO-99X"
    ctx = ModelContext(a)
    out = diffmod.ilo_coupling_diff(ctx, diffmod.find_course(a, code), None, None)
    if case in ("missing_course", "no_goals"):
        assert out["rows"] == []
    else:
        assert out["rows"] and out["any_opaque"] is True
