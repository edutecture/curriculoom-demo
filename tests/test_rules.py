from __future__ import annotations

import json
from dataclasses import asdict

import pytest

from app.validation.rules import (
    r04_goals_connected_ilos as r04, r05_goal_uniqueness as r05,
    r12_orphan_goals as r12, r06_weight_sum as r06,
    r07_required_fields as r07,
)
from builders import DEFS, ModelBuilder, catalogue_of, curricula_of, goals_of, values_of
from conftest import by_scope, long_text_body, long_text_para, run


def test_r04_goals_coupled_to_ilos():
    b = ModelBuilder()
    b.ilo("771", "ILO-1")
    b.goal("99001", "G1", ilos=["771"])
    b.goal("99002", "G2", ilos=[])
    b.course("201", "Course Alpha", goals=["99001", "99002", "99999"])
    b.course("202", "Course Beta", goals=["99001"])
    f = by_scope(run(r04, b))
    assert f["goal:99002"].status == "fail"
    assert "not connected" in f["goal:99002"].message
    assert f["goal:99999"].status == "fail"
    assert "not present in dump" in f["goal:99999"].message
    assert f["course:202"].status == "pass"
    assert "course:201" not in f

def test_r04_dangling_ilo_reference_fails():
    b = ModelBuilder()
    b.ilo("771", "ILO-1")
    b.goal("99001", "G1", ilos=["771", "777"])
    b.goal("99002", "G2", ilos=["777"])
    b.course("201", "Course Alpha", goals=["99001", "99002"])
    f = by_scope(run(r04, b))
    assert f["goal:99001"].status == "fail"
    assert "dangling" in f["goal:99001"].message
    assert f["goal:99001"].evidence["dangling_ilo_ids"] == ["777"]
    assert f["goal:99002"].status == "fail"
    assert "no remaining valid programme ILO connection" in f["goal:99002"].message
    assert "course:201" not in f

def test_r04_evidence_shows_human_codes():
    b = ModelBuilder()
    b.ilo("771", "ILO-A")
    b.ilo("772", "ILO-B")
    b.goal("99001", "G-ALPHA", ilos=["771", "772"])
    b.goal("99002", "G-BETA", ilos=[])
    b.goal("99003", "G-GAMMA", ilos=["771", "888"])
    b.course("201", "Course Alpha", goals=["99001"])
    b.course("202", "Course Beta", goals=["99002"])
    b.course("203", "Course Gamma", goals=["99003"])
    f = by_scope(run(r04, b))

    pass_ev = f["course:201"].evidence
    assert pass_ev["goals"] == {"99001": ["771", "772"]}
    assert pass_ev["couplings"] == {"G-ALPHA": ["ILO-A", "ILO-B"]}

    assert f["goal:99002"].evidence["goal_code"] == "G-BETA"

    dangle_ev = f["goal:99003"].evidence
    assert dangle_ev["goal_code"] == "G-GAMMA"
    assert dangle_ev["resolved_ilo_codes"] == ["ILO-A"]
    assert dangle_ev["dangling_ilo_codes"] == ["888"]
    assert dangle_ev["dangling_ilo_ids"] == ["888"]

def test_r04_code_resolution_falls_back_to_id_when_abbreviation_missing():
    b = ModelBuilder()
    b.ilo("771", "")
    b.goal("99001", "", ilos=["771"])
    b.course("201", "Course Alpha", goals=["99001"])
    f = by_scope(run(r04, b))
    assert f["course:201"].evidence["couplings"] == {"99001": ["771"]}

def test_r04_a_course_without_course_ilos_is_not_applicable_not_a_pass():
    b = ModelBuilder()
    b.ilo("771", "ILO-1", goal_ids=["99001"])
    b.goal("99001", "A-1", "Explain", ilos=["771"])
    b.course("201", "Course Alpha", goals=["99001"])
    b.course("202", "No course ILOs")
    f = by_scope(run(r04, b))
    assert f["course:201"].status == "pass"
    assert f["course:202"].status == "na"
    assert "no course ILOs" in f["course:202"].message

    alone = ModelBuilder()
    alone.course("202", "No course ILOs")
    assert [x.status for x in run(r04, alone)] == ["na"]


def test_r05_duplicate_goals_warn():
    b = ModelBuilder()
    b.goal("99001", "GOAL-1", "Explain X")
    b.goal("99002", "goal-1 ", "Other thing")
    b.goal("99004", "G4", "Shared  description")
    b.goal("99005", "G5", "shared description")
    b.course("201", "Course Alpha", goals=["99001", "99002"])
    findings = run(r05, b)
    assert [f.status for f in findings] == ["warn", "warn"]
    scoped = {f.scope: f for f in findings}
    assert "course:201" in scoped
    assert "abbreviation" in scoped["course:201"].evidence["criteria"]
    assert "programme" in scoped
    assert "description" in scoped["programme"].evidence["criteria"]

def test_r05_unique_goals_pass():
    b = ModelBuilder()
    b.goal("99001", "G1", "Explain X")
    b.goal("99002", "G2", "Apply Y")
    b.course("201", "Course Alpha", goals=["99001", "99002"])
    (finding,) = run(r05, b)
    assert finding.status == "pass" and finding.scope == "programme"

def test_r12_orphan_goals_trigger():
    b = ModelBuilder()
    b.goal("99101", "G1")
    b.goal("99102", "G2")
    b.goal("99103", "G3")
    b.goal("99104", "G4")
    b.course("201", "Course Alpha", goals=["99102", "99104"])
    b.assessment("301", "A1", "201", goals=["99101", "99104"])
    f = by_scope(run(r12, b))
    assert f["goal:99101"].status == "fail"
    assert f["goal:99101"].evidence["check"] == "ghost-assessed"
    assert f["goal:99102"].status == "warn"
    assert f["goal:99102"].evidence["check"] == "unassessed"
    assert "goal:99104" not in f
    assert "goal:99103" not in f
    note = f["programme"]
    assert note.status == "manual"
    assert note.evidence["goals_skipped"] == 1
    assert note.evidence["skipped_goal_ids"] == ["99103"]
    assert "1 of 4 goals in this snapshot is referenced by no course" in note.message
    assert "so it was NOT judged" in note.message

def test_r12_never_reports_pass_when_it_skipped_goals():
    b = ModelBuilder()
    b.goal("99001", "G1")
    b.goal("99002", "FOREIGN")
    values_of(goals_of(b.model)["99002"])["curriculum_ref"] = "499"
    curricula_of(b.model)["499"] = {"abbreviation": None,
                                  "description": "MSc Other Programme"}
    b.course("201", "Course Alpha", goals=["99001"])
    b.assessment("301", "A1", "201", goals=["99001"])
    (finding,) = run(r12, b)
    assert finding.status == "manual"
    assert finding.scope == "programme"
    assert finding.evidence["skipped_by_curriculum"] == {"MSc Other Programme": 1}

def test_r12_cross_course_ghost_grading_fails_per_assessment():
    b = ModelBuilder()
    b.goal("99001", "G1")
    b.goal("99002", "G2")
    b.course("201", "Course Alpha", goals=["99001"])
    b.course("202", "Course Beta", goals=["99002"])
    b.assessment("301", "A1", "201", goals=["99001", "99002"])
    b.assessment("302", "B1", "202", goals=["99002"])
    f = by_scope(run(r12, b))
    assert f["assessment:301"].status == "fail"
    assert f["assessment:301"].evidence["check"] == "grades-undeclared-goal"
    assert "99002" in f["assessment:301"].evidence["undeclared_goals"]
    assert "goal:99001" not in f
    assert "goal:99002" not in f
    assert "assessment:302" not in f

def test_r12_consistent_goals_pass():
    b = ModelBuilder()
    b.goal("99001", "G1")
    b.course("201", "Course Alpha", goals=["99001"])
    b.assessment("301", "A1", "201", goals=["99001"])
    (finding,) = run(r12, b)
    assert finding.status == "pass"

def test_r06_weight_sum():
    b = ModelBuilder()
    b.course("201", "Course Alpha")
    b.assessment("301", "A1", "201", weight="40")
    b.assessment("302", "A2", "201", weight="50")
    b.course("202", "Course Beta")
    b.assessment("303", "B1", "202", weight="60")
    b.assessment("304", "B2", "202", weight="40")
    b.course("203", "Course Gamma")
    b.assessment("305", "C1", "203")
    b.course("204", "Course Delta")
    f = by_scope(run(r06, b))
    assert f["course:201"].status == "warn"
    assert "90%" in f["course:201"].message
    assert f["course:202"].status == "pass"
    assert f["course:203"].status == "warn"
    assert f["course:204"].status == "manual"


@pytest.mark.parametrize("weights", [
    ("100", "oops"),
    ("4%0", "60"),
    ("-10", "110"),
    ("Infinity", "100"),
    ("nan", "100"),
    ("1e2",),
])
def test_r06_never_passes_a_course_with_an_unreadable_weight(weights):
    b = ModelBuilder()
    b.course("201", "Course Alpha")
    for n, w in enumerate(weights):
        b.assessment(str(301 + n), f"A{n + 1}", "201", weight=w)
    (finding,) = run(r06, b)
    assert finding.status == "warn"
    assert "not a percentage" in finding.message
    typed = {row["value"] for row in finding.evidence["invalid_weights"]}
    assert typed and typed <= set(weights)
    for row in finding.evidence["invalid_weights"]:
        assert repr(row["value"]) in finding.message
    json.dumps(asdict(finding), allow_nan=False)


def test_r06_all_weights_unreadable_is_a_warn_without_a_sum():
    b = ModelBuilder()
    b.course("201", "Course Alpha")
    b.assessment("301", "A1", "201", weight="tbd")
    (finding,) = run(r06, b)
    assert finding.status == "warn"
    assert "sum" not in finding.evidence
    assert finding.evidence["weights"] == []


def test_r06_zero_is_a_weight_and_blank_is_not():
    b = ModelBuilder()
    b.course("201", "Course Alpha")
    b.assessment("301", "Exam", "201", weight="100")
    b.assessment("302", "Practice quiz", "201", weight="0")
    b.assessment("303", "Not entered", "201", weight="")
    (finding,) = run(r06, b)
    assert finding.status == "warn"
    assert [w["assessment"] for w in finding.evidence["weights"]] == ["301", "302"]
    assert [w["assessment"] for w in finding.evidence["no_weight"]] == ["303"]
    assert "invalid_weights" not in finding.evidence


def test_r07_required_fields_warn_with_tooltip():
    b = ModelBuilder()
    b.course("201", "Course Alpha", course_code=None)
    b.course("202", "Course Beta", course_code="DEMO-02")
    (finding,) = run(r07, b)
    assert finding.status == "warn" and finding.scope == "course:201"
    assert "course_code" in finding.message
    assert DEFS["course_code"][4] in finding.message

def test_r07_all_filled_single_pass():
    b = ModelBuilder()
    b.course("201", "Course Alpha", course_code="DEMO-01")
    b.assessment("301", "A1", "201", weight="100")
    (finding,) = run(r07, b)
    assert finding.status == "pass" and finding.scope == "programme"


def _with_required_long_text(b: ModelBuilder, field_key: str = "workload_description"):
    catalogue_of(b.model)[DEFS[field_key][0]]["required"] = True
    return field_key


def test_r07_judges_a_required_document_on_its_text():
    b = ModelBuilder()
    doc = _with_required_long_text(b)
    b.course("201", "Blank body", course_code="DEMO-01")
    b.set_long_text("201", doc, exists=True, fetched=True,
                   value=long_text_body(long_text_para()))
    b.course("202", "Real text", course_code="DEMO-02")
    b.set_long_text("202", doc, exists=True, fetched=True,
                   value=long_text_body(long_text_para("Total workload 150 hours.")))
    b.course("203", "Left blank at the source", course_code="DEMO-03")
    b.set_long_text("203", doc, exists=False)
    f = by_scope(run(r07, b))
    assert set(f) == {"course:201", "course:203"}
    for scope in f:
        assert f[scope].status == "warn"
        assert [m["field_key"] for m in f[scope].evidence["missing"]] == [doc]


def test_r07_does_not_call_an_unretrieved_document_empty():
    b = ModelBuilder()
    doc = _with_required_long_text(b)
    b.course("201", "Unretrieved", course_code="DEMO-01")
    b.set_long_text("201", doc, exists=True)
    (finding,) = run(r07, b)
    assert finding.status == "manual" and finding.scope == "course:201"
    assert [m["field_key"] for m in finding.evidence["not_in_snapshot"]] == [doc]
    assert "missing" not in finding.evidence
    assert "not in this snapshot" in finding.message


def test_r07_warns_for_the_empty_field_and_still_names_the_unretrieved_one():
    b = ModelBuilder()
    doc = _with_required_long_text(b)
    b.course("201", "Both", course_code=None)
    b.set_long_text("201", doc, exists=True)
    (finding,) = run(r07, b)
    assert finding.status == "warn"
    assert [m["field_key"] for m in finding.evidence["missing"]] == ["course_code"]
    assert [m["field_key"] for m in finding.evidence["not_in_snapshot"]] == [doc]


def test_r07_judges_only_the_fields_a_record_carries():
    b = ModelBuilder()
    b.course("201", "No code cell")
    b.assessment("301", "A1", "201", weight="100")
    (finding,) = run(r07, b)
    assert finding.status == "pass" and finding.scope == "programme"


def test_r07_assessment_finding_names_its_course():
    b = ModelBuilder()
    catalogue_of(b.model)[DEFS["assessment_weight_percent"][0]]["required"] = True
    b.course("201", "Course One", course_code="C-1")
    b.assessment("301", "Exam", "201", weight="")
    (finding,) = run(r07, b)
    assert finding.scope == "assessment:301"
    assert finding.evidence["course"] == "Course One"

