from __future__ import annotations

from app.validation.messages_common import (
    _s,
    _join,
    _subject,
    _cap,
    _BY_DATE,
)


def _count(value) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _listed(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def build(scope, scope_name, status, message, evidence):
    subject = _subject(scope, scope_name)
    check = evidence.get("check")
    if check == "ghost-assessed":
        graders = _join(evidence.get("assessments"))
        graders_part = graders or "one or more assessments"
        return (
            f"{_cap(subject)} is graded by {graders_part} but is "
            "declared as a course goal by no course in this dump — students "
            "would be graded on a goal outside every "
            "syllabus. Please declare the goal in the appropriate course's "
            f"goal set, or remove it from these assessments {_BY_DATE}.")
    if check == "grades-undeclared-goal":
        goals = _join((evidence.get("undeclared_goals") or {}).values())
        course = _s(evidence.get("course")).strip()
        if not course:
            return (
                f"{_cap(subject)} grades goal(s) {goals}, but the assessment "
                "is not placed under any course, so no course declares them. "
                "Please place the assessment under its course, or remove the "
                f"goals from it {_BY_DATE}.")
        return (
            f"{_cap(subject)} grades goal(s) {goals} that its own course "
            f"'{course}' does not declare. Please declare these goals in the "
            "course's goal set "
            f"or remove them from the assessment {_BY_DATE}.")
    if check == "unassessed":
        courses = _join(evidence.get("courses"))
        return (
            f"{_cap(subject)}, declared by course(s) {courses}, is "
            "assessed by no assessment. Please cover the goal in the "
            "assessment plan, or remove it from the course if it is no longer "
            f"a goal {_BY_DATE}.")
    own = _count(evidence.get("goals_skipped_own_curriculum"))
    other_count = _count(evidence.get("goals_skipped_other_curricula"))
    if other_count and not evidence.get("own_curricula"):
        referenced = evidence.get("goals_linked")
        if referenced is None or isinstance(referenced, bool):
            why = ""
        elif referenced:
            why = (" The goals that courses and assessments do reference "
                   "name no curriculum.")
        else:
            why = " No goal is referenced at all."
        return (
            f"In this snapshot, {other_count} goal(s) are referenced by no course "
            f"and no assessment, so they were not judged.{why} It cannot be "
            "told which curriculum is the programme's own. Please check "
            "whether these goals are remnants "
            "of deleted or redesigned courses or belong to another programme "
            f"{_BY_DATE}.")
    groups, asks = [], []
    if own:
        groups.append(f"{own} goal(s) of the programme's own curriculum")
        asks.append("check whether the own-curriculum goals are genuine "
                    "remnants of deleted or redesigned courses")
    if other_count:
        groups.append(f"{other_count} goal(s) of other curricula present in this "
                      "snapshot")
        asks.append("review the goals of other curricula in a snapshot of the "
                    "programme that owns them")
    unnamed = _count(evidence.get("goals_skipped_no_curriculum"))
    if unnamed:
        groups.append(f"{unnamed} goal(s) that name no curriculum")
        asks.append("check whose the goals without a curriculum are")
    if not groups:
        return None
    return (
        "In this snapshot, " + _listed(groups) + " are referenced by "
        "no course and no assessment, so they were not judged. Please "
        + ", and ".join(asks) + f" {_BY_DATE}.")
