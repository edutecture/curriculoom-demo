from __future__ import annotations

from app.validation.context import ModelContext
from app.validation.engine import Finding

RULE = {
    "id": "R12",
    "title": "Orphan / remnant / ghost-assessed goals",
    "checklist": "",
    "group": "consistency",
    "default_in_reports": False,
    "order": 910,
    "description": (
        "Every goal this snapshot is entitled to judge must be consistently "
        "referenced: warn on course goals no assessment covers; fail on goals "
        "assessed by an assessment while no course declares them. Goals "
        "referenced by no course and no assessment are counted once, at "
        "programme level, never judged: a snapshot may hold goals of "
        "curricula other than its own. Independently, every assessment may "
        "only grade goals its own (nearest) course declares — an assessment "
        "grading a goal outside its own course's goals fails per assessment."
    ),
}


def _dedup(names: list[str]) -> list[str]:
    seen: set[str] = set()
    return [n for n in names if not (n in seen or seen.add(n))]


def run(ctx: ModelContext) -> list[Finding]:
    course_refs: dict[str, list[str]] = {}
    for course in ctx.courses():
        for gid in ctx.course_goal_ids(course):
            course_refs.setdefault(gid, []).append(
                course.get("name") or course["id"])
    assess_refs: dict[str, list[str]] = {}
    assess_course_refs: dict[str, list[str]] = {}
    for assessment in ctx.assessments():
        owner = ctx.course_of(assessment)
        for gid in ctx.assessed_goal_ids(assessment):
            assess_refs.setdefault(gid, []).append(
                assessment.get("name") or assessment["id"])
            if owner:
                assess_course_refs.setdefault(gid, []).append(
                    owner.get("name") or owner["id"])

    in_scope = ctx.referenced_goal_ids()
    ghosts: list[Finding] = []
    unassessed: list[Finding] = []
    for gid in sorted(in_scope, key=lambda g: (len(g), g)):
        label = ctx.goal_label(gid)
        in_course, in_assessment = gid in course_refs, gid in assess_refs
        absent = ({} if gid in ctx.goals() else {"goal_in_snapshot": False})
        if in_assessment and not in_course:
            ghosts.append(Finding(
                RULE["id"], "fail", f"goal:{gid}", label,
                f"ghost-assessed: {len(assess_refs[gid])} assessment(s) "
                "grade this goal but no course declares it — students are "
                "graded on a goal outside every syllabus",
                {"check": "ghost-assessed", "goal": label,
                 "assessments": _dedup(assess_refs[gid]),
                 "assessment_courses": _dedup(assess_course_refs.get(gid, [])),
                 "courses": [], **absent}))
        elif in_course and not in_assessment:
            unassessed.append(Finding(
                RULE["id"], "warn", f"goal:{gid}", label,
                "declared as a course goal but assessed by no assessment",
                {"check": "unassessed", "goal": label,
                 "courses": _dedup(course_refs[gid]),
                 "assessments": [], **absent}))

    cross_course: list[Finding] = []
    for assessment in ctx.assessments():
        assessed = ctx.assessed_goal_ids(assessment)
        if not assessed:
            continue
        course = ctx.course_of(assessment)
        declared = set(ctx.course_goal_ids(course)) if course else set()
        undeclared = [g for g in assessed if g not in declared]
        if not undeclared:
            continue
        scope, scope_name = ctx.scope(assessment)
        course_name = (course.get("name") or course["id"]) if course else None
        cross_course.append(Finding(
            RULE["id"], "fail", scope, scope_name,
            "grades goal(s) its own course does not declare: "
            + "; ".join(ctx.goal_label(g) for g in undeclared)
            + (f" (course: {course_name})" if course_name
               else " (assessment has no course ancestor)"),
            {"check": "grades-undeclared-goal",
             "course": course_name,
             "declared_course_goal_ids": sorted(declared),
             "undeclared_goals": {g: ctx.goal_label(g) for g in undeclared},
             "assessed_goal_ids": assessed}))

    findings = ghosts + cross_course + unassessed
    skipped = ctx.unreferenced_goal_ids()
    if skipped:
        evidence = ctx.goal_scope_evidence()
        own = evidence["goals_skipped_own_curriculum"]
        other_curricula = evidence["goals_skipped_other_curricula"]
        n = len(skipped)

        def who(count: int) -> str:
            if n == 1:
                return "It belongs"
            if count == n:
                return f"All {n} belong"
            return f"{count} of them {'belongs' if count == 1 else 'belong'}"

        parts = [f"{n} of {len(ctx.goals())} goals in this snapshot "
                 f"{'is' if n == 1 else 'are'} referenced by no course and no "
                 f"assessment, so {'it was' if n == 1 else 'they were'} NOT "
                 "judged."]
        if own:
            one = own == 1
            parts.append(
                f"{who(own)} to this snapshot's own curriculum "
                f"({', '.join(evidence['own_curricula']) or 'unknown'}) — "
                f"{'that is likely a genuine remnant' if one else 'those are likely genuine remnants'} "
                "of deleted or redesigned courses "
                "(or of courses a snapshot of part of the year leaves out); "
                f"{'its id is' if one else 'their ids are'} "
                "listed in the evidence under "
                "`skipped_own_curriculum_goal_ids`.")
        if other_curricula and not evidence["own_curricula"]:
            reason = ("No course or assessment in this snapshot references "
                      "any goal" if not ctx.referenced_goal_ids() else
                      "The goals this snapshot's courses and assessments "
                      "reference name no curriculum")
            parts.append(
                f"{reason}, "
                "so it cannot be told which curriculum is the snapshot's own: "
                "the unreferenced goals may be remnants of this programme or "
                "goals of another one (see evidence for the curricula "
                "involved).")
        elif other_curricula:
            one = other_curricula == 1
            parts.append(
                f"{who(other_curricula)} to "
                f"{'a curriculum' if one else 'curricula'} other than the "
                "snapshot's own: this snapshot holds goals of other "
                "curricula, and calling those remnants would report a "
                "programme that is not under "
                f"review — check {'it' if one else 'them'} in a "
                "snapshot of the programme that owns "
                f"{'it' if one else 'them'} (see evidence for the "
                "curricula involved).")
        unnamed = evidence.get("goals_skipped_no_curriculum", 0)
        if unnamed:
            one = unnamed == 1
            parts.append(
                f"{who(unnamed)} to no curriculum on record (the goal names "
                "none), so it cannot be told whether "
                f"{'it is a remnant' if one else 'they are remnants'} of this "
                "programme or of another one.")
        findings.append(Finding(
            RULE["id"], "manual", "programme", ctx.programme().get("name", ""),
            " ".join(parts), evidence))
    if not findings and not ctx.goals() and not in_scope:
        findings.append(Finding(
            RULE["id"], "na", "programme", ctx.programme().get("name", ""),
            "this snapshot holds no goals, so there is nothing to check",
            {"goals_checked": 0}))
    elif not findings:
        judged = len(in_scope)
        counted = ("the 1 referenced goal is" if judged == 1
                   else f"all {judged} referenced goals are")
        findings.append(Finding(
            RULE["id"], "pass", "programme", ctx.programme().get("name", ""),
            f"{counted} declared by a course and graded by an assessment, "
            "and every assessment grades only goals its own course declares",
            {"goals_checked": judged}))
    return findings
