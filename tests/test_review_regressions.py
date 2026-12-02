from __future__ import annotations

import pytest
from builders import DEFS, ModelBuilder, catalogue_of, curricula_of, field_id_of, goals_of, record_of, values_of
from conftest import by_scope, run
from fastapi.testclient import TestClient

from app.validation.cells import id_list, id_order
from app.validation.context import ModelContext
from app.validation.messages import boilerplate, copy_all
from app.validation.rules import (
    r04_goals_connected_ilos as r04, r05_goal_uniqueness as r05, r06_weight_sum as r06,
    r07_required_fields as r07, r12_orphan_goals as r12,
)


@pytest.fixture
def client(tmp_data):
    from app.main import app
    return TestClient(app, follow_redirects=False)


def _as_dict(f) -> dict:
    return {"rule_id": f.rule_id, "status": f.status, "scope": f.scope,
            "scope_name": f.scope_name, "message": f.message,
            "evidence": f.evidence}


def test_r06_warns_about_an_assessment_without_a_weight_although_the_rest_adds_up():
    b = ModelBuilder()
    b.course("201", "Course Alpha", course_code="DEMO-01")
    b.assessment("301", "Exam", "201", weight="60")
    b.assessment("302", "Project", "201", weight="40")
    b.assessment("303", "Practice quiz", "201")
    (f,) = run(r06, b)
    assert f.status == "warn" and f.evidence["sum_ok"] is True
    assert "1 assessment(s) have no weight: Practice quiz." in f.message
    assert "enter 0 for one that does not count" in f.message
    assert "sum to 100%" in f.message
    text = boilerplate(_as_dict(f))
    assert "no weight is entered for: Practice quiz" in text
    assert "instead of 100%" not in text
    record_of(b.model, "303")["fields"]["assessment_weight_percent"] = b._cell(
        "assessment_weight_percent", value="0")
    (f,) = run(r06, b)
    assert f.status == "pass" and f.message == "Assessment weights sum to 100%."


def test_r06_warns_when_no_assessment_has_a_weight():
    b = ModelBuilder()
    b.course("201", "Course Alpha", course_code="DEMO-01")
    b.assessment("301", "Exam", "201")
    b.assessment("302", "Project", "201")
    (f,) = run(r06, b)
    assert f.status == "warn"
    assert f.message.startswith("None of the 2 assessment(s) of this course has a weight: Exam, Project.")
    assert "no assessment has a weight: Exam, Project" in boilerplate(_as_dict(f))


def test_r06_copy_text_lists_zero_weights():
    b = ModelBuilder()
    b.course("201", "Course Alpha", course_code="DEMO-01")
    b.assessment("301", "Exam", "201", weight="60")
    b.assessment("302", "Practice quiz", "201", weight="0")
    (f,) = run(r06, b)
    assert f.status == "warn"
    text = boilerplate(_as_dict(f))
    assert "Exam=60%" in text and "Practice quiz=0%" in text


def test_r12_judges_a_declared_goal_the_goals_table_does_not_hold():
    b = ModelBuilder()
    b.goal("99001", "A-1", "Explain")
    b.course("201", "Course Alpha", goals=["99001"], course_code="DEMO-01")
    b.assessment("301", "Exam", "201", weight="100", goals=["99001"])
    b.course("202", "Course Beta", goals=["99999"], course_code="DEMO-02")
    findings = run(r12, b)
    assert [f.status for f in findings] == ["warn"]
    assert findings[0].scope == "goal:99999"
    assert findings[0].evidence["goal_in_snapshot"] is False


def test_integer_goal_ids_read_like_string_ones():
    b = ModelBuilder()
    b.goal("99001", "A-1", "Explain")
    b.course("201", "Course Alpha", goals=["99001"], course_code="DEMO-01")
    b.assessment("301", "Exam", "201", weight="100", goals=["99001"])
    record_of(b.model, "201")["fields"]["course_goals"]["goal_ids"] = [99001]
    assert [f.status for f in run(r12, b)] == ["pass"]


def test_an_empty_snapshot_is_not_applicable_not_a_pass():
    for rule in (r05, r07, r12):
        (f,) = run(rule, ModelBuilder())
        assert f.status == "na", rule.RULE["id"]


def test_copy_text_of_a_not_applicable_finding_does_not_claim_a_pass():
    text = boilerplate({"rule_id": "R04", "status": "na", "scope": "course:201",
                        "scope_name": "Course Alpha",
                        "message": "this course declares no course ILOs, so "
                                   "there is nothing to connect",
                        "evidence": {}})
    assert "did not apply" in text and "positive" not in text


def test_r07_warning_also_names_a_document_that_could_not_be_checked():
    b = ModelBuilder()
    b.course("201", "Course Alpha", course_code="")
    catalogue_of(b.model)[
        field_id_of(record_of(b.model, "201")["fields"]["course_code"])]["required"] = True
    b.set_long_text("201", "workload_description", exists=True)
    wl = field_id_of(record_of(b.model, "201")["fields"]["workload_description"])
    catalogue_of(b.model)[wl]["required"] = True
    f = next(f for f in run(r07, b) if f.scope == "course:201")
    assert f.status == "warn"
    assert "could not be checked" in f.message
    assert "could not be checked" in boilerplate(_as_dict(f))


def test_r05_copy_text_lists_every_goal_of_a_shared_abbreviation():
    b = ModelBuilder()
    for gid, text in (("99001", "one"), ("99002", "two"), ("99003", "three")):
        b.goal(gid, "X", text)
    b.course("201", "Course Alpha", goals=["99001", "99002", "99003"],
             course_code="DEMO-01")
    f = next(f for f in run(r05, b) if f.status == "warn")
    text = boilerplate(_as_dict(f))
    for word in ("one", "two", "three"):
        assert f'X ("{word}")' in text


def test_r12_note_names_only_the_half_that_holds_goals():
    b = ModelBuilder()
    b.goal("99001", "A-1", "Explain")
    b.goal("99002", "A-2", "Left over")
    b.course("201", "Course Alpha", goals=["99001"], course_code="DEMO-01")
    b.assessment("301", "Exam", "201", weight="100", goals=["99001"])
    note = next(f for f in run(r12, b) if f.status == "manual")
    text = boilerplate(_as_dict(note))
    assert "own curriculum" in text and "other curricula" not in text


def test_r12_note_does_not_blame_other_curricula_when_nothing_is_referenced():
    b = ModelBuilder()
    b.goal("99001", "A-1", "Explain")
    b.goal("99002", "A-2", "Apply")
    b.course("201", "Course Alpha", course_code="DEMO-01")
    note = next(f for f in run(r12, b) if f.status == "manual")
    assert "other than the snapshot's own" not in note.message
    assert "cannot be told" in note.message
    assert "cannot be told" in boilerplate(_as_dict(note))


def test_r04_judges_a_goal_only_a_repeat_twin_declares():
    b = ModelBuilder()
    b.ilo("771", "ILO-1")
    b.goal("99001", "G1", "Explain", ilos=["771"])
    b.goal("99002", "G2", "Apply")
    b.course("201", "Twin", goals=["99001"])
    b.course("202", "Twin", goals=["99002"], is_repeat=True)
    f = by_scope(run(r04, b))
    assert f["goal:99002"].status == "fail"
    assert f["goal:99002"].evidence["referenced_by_courses"] == ["Twin"]
    assert "course:201" not in f and "course:202" not in f


def test_r04_counts_one_course_ilo_in_the_singular():
    b = ModelBuilder()
    b.ilo("771", "ILO-1")
    b.goal("99001", "G1", "Explain", ilos=["771"])
    b.course("201", "Course Alpha", goals=["99001"])
    (f,) = run(r04, b)
    assert f.message == "the course ILO is connected to at least one programme ILO"


def test_r04_reads_a_single_ilo_id_as_one_id():
    assert id_list("12") == ["12"] and id_list(12) == ["12"]
    assert id_list(None) == [] and id_list(["7", 8, None]) == ["7", "8"]
    b = ModelBuilder()
    b.ilo("771", "ILO-1")
    b.goal("99001", "G1", "Explain", ilos=["771"])
    goals_of(b.model)["99001"]["ilo_ids"] = "771"
    b.course("201", "Course Alpha", goals=["99001"])
    (f,) = run(r04, b)
    assert f.status == "pass"


def test_r04_copy_text_asks_to_remove_a_dead_link_when_a_valid_one_remains():
    b = ModelBuilder()
    b.ilo("771", "ILO-1")
    b.goal("99001", "G1", "Explain", ilos=["771", "799"])
    b.course("201", "Course Alpha", goals=["99001"])
    (f,) = run(r04, b)
    text = boilerplate(_as_dict(f))
    assert "remove the connection that no longer resolves" in text
    assert "reconnect" not in text


def test_r05_does_not_compare_goals_of_different_curricula():
    b = ModelBuilder()
    b.goal("99001", "ADS-G1", "Explain X")
    b.goal("99002", "ADS-G1", "Explain X")
    values_of(goals_of(b.model)["99002"])["curriculum_ref"] = "499"
    b.course("201", "Course Alpha", goals=["99001"])
    (f,) = run(r05, b)
    assert f.status == "pass"
    assert f.evidence == {"goals_checked": 1, "goals_not_compared": 1}
    assert ("1 unreferenced goal(s) of curricula other than the snapshot's "
            "own were not compared") in f.message
    assert "pulled" not in f.message


def test_r12_copy_text_names_goals_of_other_curricula_by_ownership():
    b = ModelBuilder()
    b.goal("99001", "A-1", "Explain")
    b.goal("99002", "B-1", "Elsewhere")
    values_of(goals_of(b.model)["99002"])["curriculum_ref"] = "499"
    b.course("201", "Course Alpha", goals=["99001"], course_code="DEMO-01")
    b.assessment("301", "Exam", "201", weight="100", goals=["99001"])
    note = next(f for f in run(r12, b) if f.status == "manual")
    text = boilerplate(_as_dict(note))
    assert "1 goal(s) of other curricula present in this snapshot" in text
    assert "review the goals of other curricula" in text
    assert "pulled" not in text


def test_r05_reports_a_duplicate_inside_another_curriculum_only_when_referenced():
    b = ModelBuilder()
    b.goal("99001", "A-1", "Explain")
    b.goal("99002", "X-1", "Wording one")
    b.goal("99003", "X-1", "Wording two")
    for gid in ("99002", "99003"):
        values_of(goals_of(b.model)[gid])["curriculum_ref"] = "499"
    curricula_of(b.model)["499"] = {"abbreviation": "OTHER", "description": "x"}
    b.course("201", "Course Alpha", goals=["99001"])
    (f,) = run(r05, b)
    assert f.status == "pass" and f.evidence["goals_not_compared"] == 2
    b.course("202", "Course Beta", goals=["99001", "99002"])
    (f,) = [x for x in run(r05, b) if x.status == "warn"]
    assert f.scope == "programme" and f.evidence["curriculum"] == "OTHER"
    assert "across the curriculum OTHER" in f.message


def test_r05_still_compares_unreferenced_goals_that_name_no_curriculum():
    b = ModelBuilder()
    b.goal("99001", "A-1", "Explain")
    b.goal("99002", "X-1", "one")
    b.goal("99003", "X-1", "two")
    for gid in ("99002", "99003"):
        values_of(goals_of(b.model)[gid])["curriculum_ref"] = None
    b.course("201", "Course Alpha", goals=["99001"])
    (f,) = run(r05, b)
    assert f.status == "warn" and f.scope == "programme"


def test_r05_scopes_a_group_to_the_one_course_that_holds_all_its_goals():
    b = ModelBuilder()
    b.goal("99001", "AB", "one")
    b.goal("99002", "AB", "two")
    b.course("201", "Course Alpha", goals=["99001", "99002"])
    b.course("202", "Course Beta", goals=["99001"])
    (f,) = run(r05, b)
    assert f.scope == "course:201"


def test_r05_pass_text_does_not_call_blank_abbreviations_unique():
    b = ModelBuilder()
    b.goal("99001", " ", "one")
    b.goal("99002", "  ", "two")
    b.course("201", "Course Alpha", goals=["99001", "99002"])
    (f,) = run(r05, b)
    assert f.status == "pass"
    assert "unique" not in f.message and "empty values are not compared" in f.message


def test_r06_copy_text_lists_assessments_that_share_a_name():
    b = ModelBuilder()
    b.course("201", "Course Alpha", course_code="DEMO-01")
    b.assessment("301", "Exam", "201", weight="30")
    b.assessment("302", "Exam", "201", weight="30")
    b.assessment("303", "Project", "201", weight="30")
    b.assessment("304", "Quiz", "201")
    b.assessment("305", "Quiz", "201")
    (f,) = run(r06, b)
    text = boilerplate(_as_dict(f))
    assert "(Exam=30%, Exam=30%, Project=30%)" in text
    assert "No weight is entered for: Quiz, Quiz." in text


def test_r06_judges_the_sum_it_prints():
    b = ModelBuilder()
    b.course("201", "Course Alpha", course_code="DEMO-01")
    for aid, weight in (("301", "33.3"), ("302", "33.3"), ("303", "32.89999")):
        b.assessment(aid, f"Part {aid}", "201", weight=weight)
    (f,) = run(r06, b)
    assert f.status == "pass" and "sum to 99.5%" in f.message


def test_r06_does_not_ask_a_parent_course_for_weights_its_sub_courses_hold():
    b = ModelBuilder()
    b.course("201", "Parent", course_code="DEMO-01")
    b.course("202", "Sub", course_code="DEMO-02", parent="201")
    b.assessment("301", "Exam", "202", weight="100")
    b.course("203", "Bare", course_code="DEMO-03")
    f = by_scope(run(r06, b))
    assert f["course:201"].status == "na" and "sub-course" in f["course:201"].message
    assert f["course:202"].status == "pass"
    assert f["course:203"].status == "manual"
    assert "has no assessments" in f["course:203"].message


def test_r06_reads_only_plain_digits_and_survives_a_huge_number():
    b = ModelBuilder()
    b.course("201", "Course Alpha", course_code="DEMO-01")
    b.assessment("301", "Exam", "201", weight="\uff15\uff10")
    b.assessment("302", "Project", "201", weight="50")
    b.assessment("303", "Quiz", "201", weight=10 ** 400)
    (f,) = run(r06, b)
    assert f.status == "warn"
    assert [r["name"] for r in f.evidence["invalid_weights"]] == ["Exam", "Quiz"]


def test_r07_judges_a_document_held_as_markup_or_as_a_node_list_on_its_text():
    required = DEFS["workload_description"][0]
    for blank in ("<p></p>", "<p>&nbsp;</p>", [{"type": "paragraph"}]):
        b = ModelBuilder()
        b.course("201", "Course Alpha", course_code="DEMO-01")
        b.set_long_text("201", "workload_description", exists=False, value=blank)
        catalogue_of(b.model)[required]["required"] = True
        (f,) = run(r07, b)
        assert f.status == "warn", blank
    b = ModelBuilder()
    b.course("201", "Course Alpha", course_code="DEMO-01")
    b.set_long_text("201", "workload_description", exists=False, value="<p>10 hours</p>")
    catalogue_of(b.model)[required]["required"] = True
    assert ModelContext(b.build()).required_missing(record_of(b.model, "201")) == []


def test_r07_reads_a_goal_link_by_its_ids():
    b = ModelBuilder()
    b.goal("99001", "G1", "Explain")
    b.course("201", "Course Alpha", goals=["99001"], course_code="DEMO-01")
    model = b.build()
    catalogue_of(model)[DEFS["course_goals"][0]]["required"] = True
    cell = record_of(model, "201")["fields"]["course_goals"]
    cell["value"] = None
    ctx = ModelContext(model)
    assert "course_goals" not in ctx.required_missing(record_of(model, "201"))
    cell["goal_ids"] = []
    assert "course_goals" in ctx.required_missing(record_of(model, "201"))
    cell["value"] = [0]
    assert ctx.goal_ids_of(record_of(model, "201")) == ["0"]


def test_a_cell_or_section_stored_as_null_does_not_fail_a_check():
    b = ModelBuilder()
    b.course("201", "Course Alpha", course_code="DEMO-01")
    model = b.build()
    record_of(model, "201")["fields"]["lecturers"] = None
    model["programme"] = None
    ctx = ModelContext(model)
    assert ctx.programme() == {}
    assert r07.run(ctx) and r05.run(ctx) and r12.run(ctx) and r04.run(ctx)


def test_ids_that_are_not_numbers_sort_after_the_numbers():
    assert sorted(["10", "9", "c-1", "\u00b2"], key=id_order) == ["9", "10", "c-1", "\u00b2"]


def test_goal_label_has_no_dangling_dash_and_no_shouting():
    b = ModelBuilder()
    b.goal("99001", "G1", "")
    ctx = ModelContext(b.build())
    assert ctx.goal_label("99001") == "G1"
    assert ctx.goal_label("5") == "goal 5 (not in this snapshot)"


def test_r12_judged_referenced_goals_without_a_goals_table_are_not_na():
    b = ModelBuilder()
    b.course("201", "Course Alpha", goals=["99001"], course_code="DEMO-01")
    b.assessment("301", "Exam", "201", goals=["99001"])
    (f,) = run(r12, b)
    assert f.status == "pass" and f.evidence == {"goals_checked": 1}
    assert f.message.startswith("the 1 referenced goal is declared by a course")


def test_r12_note_says_why_the_own_curriculum_is_unknown():
    b = ModelBuilder()
    b.goal("99001", "G1", "Explain")
    b.goal("99002", "G2", "Apply")
    values_of(goals_of(b.model)["99001"])["curriculum_ref"] = None
    b.course("201", "Course Alpha", goals=["99001"], course_code="DEMO-01")
    b.assessment("301", "Exam", "201", goals=["99001"])
    (f,) = run(r12, b)
    assert f.status == "manual"
    assert "references any goal" not in f.message
    assert "reference name no curriculum" in f.message
    text = boilerplate(_as_dict(f))
    assert "No goal is referenced at all" not in text
    assert "name no curriculum" in text
    old = _as_dict(f)
    old["evidence"] = {k: v for k, v in f.evidence.items() if k != "goals_linked"}
    assert "referenced at all" not in boilerplate(old)
    assert "name no curriculum" not in boilerplate(old)


def test_copy_all_files_a_ghost_goal_under_the_course_that_grades_it():
    b = ModelBuilder()
    b.goal("99001", "G1", "Explain")
    b.course("201", "Course Alpha", course_code="DEMO-01")
    b.assessment("301", "Exam", "201", goals=["99001"])
    ghost = by_scope(run(r12, b))["goal:99001"]
    assert ghost.evidence["assessment_courses"] == ["Course Alpha"]
    lines = copy_all([_as_dict(ghost)]).splitlines()
    assert "Course Alpha" in lines and "G1 — Explain" not in lines


