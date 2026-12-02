from __future__ import annotations


from app.validation.messages import boilerplate, copy_all

from conftest import msg_actionable as actionable, msg_finding as finding


def test_r04_goal_dangling_ilo_fail():
    f = boilerplate(finding(
        "R04", "fail", "goal:99761", "AB1.1 — Analyse",
        "course ILO is connected to a programme ILO that no longer exists ...",
        {"ilo_ids": ["77"], "dangling_ilo_ids": ["77"],
         "dangling_ilo_codes": ["ILO3"], "resolved_ilo_ids": [],
         "referenced_by_courses": ["Course Alpha"],
         "goal": "AB1.1 — Analyse", "goal_code": "AB1.1"}))
    actionable(f)
    assert "ILO3" in f
    assert "Course Alpha" in f
    assert "reconnect the course ILO to a valid programme" in f

def test_r05_duplicate_goal_abbreviation_warn():
    f = boilerplate(finding(
        "R05", "warn", "course:201", "Course Alpha",
        "duplicate abbreviation 'ab1' shared by 2 goals ...",
        {"criteria": ["abbreviation"], "duplicated_values": ["ab1"],
         "goals": [{"id": "99761", "abbreviation": "AB1", "description": "x",
                    "referenced_by_courses": ["Course Alpha"]},
                   {"id": "99762", "abbreviation": "AB1", "description": "y",
                    "referenced_by_courses": ["Course Alpha"]}]}))
    actionable(f)
    assert "same abbreviation ('ab1')" in f
    assert "AB1" in f
    assert "unique abbreviation" in f

def test_r12_ghost_assessed_goal_fail():
    f = boilerplate(finding(
        "R12", "fail", "goal:99761", "AB9.9 — Ghost",
        "ghost-assessed: 1 assessment(s) grade this goal but no course declares it",
        {"check": "ghost-assessed", "goal": "AB9.9 — Ghost",
         "assessments": ["Exam A"], "courses": []}))
    actionable(f)
    assert "Exam A" in f
    assert "no course" in f
    assert "outside every syllabus" in f

def test_r12_assessment_grading_undeclared_goal_fail():
    f = boilerplate(finding(
        "R12", "fail", "assessment:305", "Exam C",
        "grades goal(s) its own course does not declare: AB9.9",
        {"check": "grades-undeclared-goal", "course": "Course Alpha",
         "declared_course_goal_ids": [],
         "undeclared_goals": {"99761": "AB9.9 — X"}, "assessed_goal_ids": ["99761"]}))
    actionable(f)
    assert "AB9.9 — X" in f
    assert "Course Alpha" in f

def test_r06_weights_do_not_sum_warn():
    f = boilerplate(finding(
        "R06", "warn", "course:201", "Course Alpha",
        "Assessment weights sum to 95% instead of 100% ...",
        {"weights": [{"assessment": "301", "name": "Exam A", "assessment_weight_percent": 95.0}],
         "no_weight": [], "sum": 95.0}))
    actionable(f)
    assert "sum to 95% instead of 100%" in f
    assert "Exam A=95%" in f

def test_r04_course_ilo_missing_from_the_data_is_not_called_unconnected():
    f = boilerplate(finding(
        "R04", "fail", "goal:99001", "goal 99001 (not in this snapshot)",
        "course ILO 99001 is referenced but not present in dump",
        {"referenced_by_courses": ["Course Alpha"]}))
    actionable(f)
    assert "not part of the review data" in f
    assert "Course Alpha" in f
    assert "is not connected to any programme ILO" not in f


def test_copy_all_groups_an_assessment_finding_under_its_course():
    text = copy_all([
        finding("R07", "warn", "assessment:301", "Exam", "1 required field(s) empty",
                {"missing": [{"field_key": "w", "name": "Weight", "tooltip": ""}],
                 "course": "Course One"}),
        finding("R07", "warn", "assessment:401", "Exam", "1 required field(s) empty",
                {"missing": [{"field_key": "w", "name": "Weight", "tooltip": ""}],
                 "course": "Course Two"}),
    ])
    lines = text.splitlines()
    assert "Course One" in lines and "Course Two" in lines
    assert "Exam" not in lines


def test_r06_unreadable_weights_warn():
    f = boilerplate(finding(
        "R06", "warn", "course:201", "Course Alpha",
        "1 assessment weight(s) are not a percentage from 0 to 100: Essay='oops'.",
        {"weights": [{"assessment": "301", "name": "Exam A",
                      "assessment_weight_percent": 100.0}],
         "no_weight": [], "sum": 100.0,
         "invalid_weights": [{"assessment": "302", "name": "Essay",
                              "value": "oops"}]}))
    actionable(f)
    assert "Essay ('oops')" in f
    assert "percentage from 0 to 100" in f
    assert "instead of 100%" not in f


def test_r07_required_document_not_in_snapshot_manual():
    f = boilerplate(finding(
        "R07", "manual", "course:201", "Course Alpha",
        "1 required document(s) exist at the source but their text is not in "
        "this snapshot, so they could not be checked: workload_description",
        {"not_in_snapshot": [{"field_key": "workload_description",
                              "name": "Study-time notes", "tooltip": ""}]}))
    actionable(f)
    assert "'Study-time notes'" in f
    assert "could not be checked" in f
    assert "empty" not in f


def test_r07_required_fields_empty_warn():
    f = boilerplate(finding(
        "R07", "warn", "course:201", "Course Alpha",
        "1 required field(s) empty: study_materials ('Literature')",
        {"missing": [{"field_key": "study_materials", "name": "Literature",
                      "tooltip": "Books used"}]}))
    actionable(f)
    assert "1 required field(s)" in f
    assert "'Literature'" in f
    assert "Books used" in f

def test_error_finding_says_the_check_could_not_run():
    f = boilerplate(finding(
        "R04", "error", "programme", "Programme",
        "internal error in rule R04 — the check could not be run",
        {"error_type": "KeyError", "dangling_ilo_codes": ["ILO3"]}))
    assert "could not be run" in f
    assert "No action is required from you" in f
    assert "ILO3" not in f and "reconnect" not in f
    assert "Review check R04" in f


def test_pass_finding_becomes_confirmation():
    f = boilerplate(finding("R06", "pass", "course:201", "Course Alpha",
                            "Assessment weights sum to 100%.",
                            {"sum": 100.0, "weights": [], "no_weight": []}))
    assert "No action is required" in f
    assert "positive" in f
    assert "Review check R06" in f

def test_na_finding_becomes_confirmation():
    f = boilerplate(finding("R06", "na", "course:1", "Course Z",
                            "No graded assessments — rule does not apply",
                            {"weights": []}))
    assert "No action is required" in f
    assert "Review check R06" in f

def test_citation_carries_the_check_id_and_title_only():
    f = boilerplate(finding("R04", "fail", "goal:1", "G", "msg",
                            {"dangling_ilo_ids": ["77"]}))
    assert "(Review check R04 — Course ILOs connected to programme ILOs)" in f
    assert ", check " not in f

def test_citation_omits_empty_checklist():
    f = boilerplate(finding("R06", "warn", "course:1", "C", "msg",
                            {"sum": 95.0,
                             "weights": [{"name": "E", "assessment_weight_percent": 95.0}]}))
    assert "(Review check R06 — Assessment weights sum to 100%)" in f
    assert ", check " not in f

def test_unknown_rule_falls_back_to_generic_without_raising():
    f = boilerplate(finding("R99", "warn", "course:1", "Course Alpha",
                            "something odd happened", {"who_knows": 1}))
    actionable(f)
    assert "something odd happened" in f
    assert "Review check R99" in f

def test_missing_keys_and_empty_evidence_never_raise():
    f = boilerplate(finding("R06", "warn", "course:1", "Course Alpha",
                            "Only 40% of the final grade ..."))
    actionable(f)
    assert "Only 40%" in f
    assert isinstance(boilerplate({}), str)
    assert isinstance(boilerplate(None), str)

def test_dataclass_finding_tolerated():
    from dataclasses import dataclass, field

    @dataclass
    class F:
        rule_id: str
        status: str
        scope: str
        scope_name: str
        message: str
        evidence: dict = field(default_factory=dict)

    as_dict = boilerplate(finding("R06", "warn", "course:9", "Course Zeta",
                                  "unset", {"weights": []}))
    as_dataclass = boilerplate(F("R06", "warn", "course:9", "Course Zeta",
                                 "unset", {"weights": []}))
    assert as_dataclass == as_dict

def _sample_findings():
    return [
        finding("R12", "fail", "assessment:307", "Quiz 1", "grades an undeclared goal",
                {"course": "Course Alpha"}),
        finding("R06", "warn", "course:201", "Course Alpha", "weights 95%",
                {"sum": 95.0, "weights": [{"name": "Exam A", "assessment_weight_percent": 95.0}]}),
        finding("R04", "fail", "goal:99761", "AB1.1", "dangling ILO",
                {"dangling_ilo_codes": ["ILO3"],
                 "referenced_by_courses": ["Course Beta"]}),
        finding("R05", "pass", "course:201", "Course Alpha", "unique", {}),
        finding("R06", "na", "course:202", "Course Gamma", "no weights",
                {"weights": [], "no_weight": []}),
    ]

def test_copy_all_greeting_groups_and_closing():
    text = copy_all(_sample_findings(), "ADS-101 — Applied Demo Studies (2025-2026)")
    assert text.startswith("Dear colleagues,\n")
    assert "assessment review of ADS-101 — Applied Demo Studies (2025-2026)" in text
    assert "Course Alpha" in text
    assert "Course Beta" in text
    assert "Course Gamma" not in text
    assert "did not flag" not in text
    assert text.rstrip().endswith(
        "If you would like to discuss these findings, we are happy to "
        "schedule a meeting.")

def test_copy_all_group_order_and_within_group_order():
    text = copy_all(_sample_findings())
    alpha = text.index("Course Alpha")
    beta = text.index("Course Beta")
    assert alpha < beta
    quiz = text.index("R12")
    weights = text.index("R06")
    assert quiz < weights

def test_copy_all_no_duplicate_headers_for_clean_courses():
    findings = [finding("R05", "pass", "course:201", "Course Alpha", "unique", {})]
    text = copy_all(findings)
    assert "Course Alpha" not in text
    assert "did not flag any deficiencies" in text

def test_copy_all_deterministic_regardless_of_input_order():
    findings = _sample_findings()
    assert copy_all(findings, "Dump X") == copy_all(list(reversed(findings)), "Dump X")
    assert copy_all(findings) == copy_all(findings)

def test_copy_all_empty_list():
    text = copy_all([])
    assert text.startswith("Dear colleagues,")
    assert "did not flag any deficiencies" in text
    assert "schedule a meeting" in text

def test_copy_all_tolerates_dataclasses_and_empty_evidence():
    from dataclasses import dataclass, field

    @dataclass
    class F:
        rule_id: str
        status: str
        scope: str
        scope_name: str
        message: str
        evidence: dict = field(default_factory=dict)

    findings = [F("R42", "manual", "goal:1", "AB1", "check me"),
                {"rule_id": "R43", "status": "warn", "scope": "course:2",
                 "scope_name": "Course Beta", "message": "fix me",
                 "evidence": None}]
    text = copy_all(findings)
    assert "check me" in text
    assert "fix me" in text
    assert "Review check R42" in text
