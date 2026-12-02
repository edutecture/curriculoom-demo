from __future__ import annotations

from app.validation.context import ModelContext
from app.validation.cells import id_list
from app.validation.engine import Finding

RULE = {
    "id": "R04",
    "title": "Course ILOs connected to programme ILOs",
    "checklist": "",
    "group": "reviewer",
    "order": 60,
    "description": (
        "Every course ILO referenced by a course must be connected to at least "
        "one programme ILO that still exists in the dump (goals[gid].ilo_ids "
        "resolving in the ILO table). Course ILOs with no connection, course "
        "ILOs with dangling ILO references and missing course ILOs fail per "
        "course ILO; a course with all its course ILOs connected to resolvable "
        "programme ILOs gets one summary pass finding, and a course that "
        "declares no course ILOs is marked not applicable."
    ),
}

AUTHOR_HINT = (
    "hint for the author: connect each course ILO to at least one "
    "programme ILO."
)


def _goal_code(ctx: ModelContext, gid: str) -> str:
    goal = ctx.goals().get(str(gid)) or {}
    return ctx.row_values(goal).get("abbreviation") or str(gid)


def _ilo_code(ctx: ModelContext, iid: str) -> str:
    ilo = ctx.ilos().get(str(iid)) or {}
    return ctx.row_values(ilo).get("abbreviation") or str(iid)


def run(ctx: ModelContext) -> list[Finding]:
    findings: list[Finding] = []
    referencing: dict[str, list[str]] = {}
    course_goals: dict[str, list[str]] = {}
    groups = ctx.course_groups()
    for course, members in groups:
        gids = ctx.group_goal_ids(members)
        course_goals[course["id"]] = gids
        for gid in gids:
            referencing.setdefault(gid, []).append(
                course.get("name") or course["id"])

    bad_goals: set[str] = set()
    for gid in sorted(referencing, key=lambda g: (len(g), g)):
        goal = ctx.goals().get(gid)
        if goal is None:
            bad_goals.add(gid)
            findings.append(Finding(
                RULE["id"], "fail", f"goal:{gid}", ctx.goal_label(gid),
                f"course ILO {gid} is referenced but not present in dump — "
                "cannot verify its programme ILO connections",
                {"referenced_by_courses": referencing[gid]}))
            continue
        ilo_ids = id_list(goal.get("ilo_ids"))
        resolved = [i for i in ilo_ids if i in ctx.ilos()]
        dangling = [i for i in ilo_ids if i not in ctx.ilos()]
        if dangling:
            bad_goals.add(gid)
            findings.append(Finding(
                RULE["id"], "fail", f"goal:{gid}", ctx.goal_label(gid),
                "course ILO is connected to a programme ILO that no longer "
                "exists (dangling reference): "
                + ", ".join(dangling)
                + ("" if resolved else
                   " — no remaining valid programme ILO connection"),
                {"ilo_ids": ilo_ids,
                 "dangling_ilo_ids": dangling,
                 "resolved_ilo_ids": resolved,
                 "referenced_by_courses": referencing[gid],
                 "goal": ctx.goal_label(gid),
                 "goal_code": _goal_code(ctx, gid),
                 "dangling_ilo_codes": [_ilo_code(ctx, i) for i in dangling],
                 "resolved_ilo_codes": [_ilo_code(ctx, i) for i in resolved]}))
        elif not resolved:
            bad_goals.add(gid)
            findings.append(Finding(
                RULE["id"], "fail", f"goal:{gid}", ctx.goal_label(gid),
                "course ILO is not connected to any programme ILO "
                f"({AUTHOR_HINT})",
                {"ilo_ids": [],
                 "referenced_by_courses": referencing[gid],
                 "goal": ctx.goal_label(gid),
                 "goal_code": _goal_code(ctx, gid)}))

    for course, _members in groups:
        gids = course_goals[course["id"]]
        scope, scope_name = ctx.scope(course)
        if not gids:
            findings.append(Finding(
                RULE["id"], "na", scope, scope_name,
                "this course declares no course ILOs, so there is nothing to "
                "connect",
                {"goals": {}}))
            continue
        if any(g in bad_goals for g in gids):
            continue
        counted = ("the course ILO is" if len(gids) == 1
                   else f"all {len(gids)} course ILOs are")
        couplings: dict[str, list[str]] = {}
        for g in gids:
            codes = couplings.setdefault(_goal_code(ctx, g), [])
            for i in id_list(ctx.goals()[g].get("ilo_ids")):
                code = _ilo_code(ctx, i)
                if code not in codes:
                    codes.append(code)
        findings.append(Finding(
            RULE["id"], "pass", scope, scope_name,
            f"{counted} connected to at least one programme ILO",
            {"goals": {g: id_list(ctx.goals()[g].get("ilo_ids")) for g in gids},
             "couplings": couplings}))
    return findings
