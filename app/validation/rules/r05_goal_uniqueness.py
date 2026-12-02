from __future__ import annotations

import re

from app.validation.context import ModelContext
from app.validation.engine import Finding

RULE = {
    "id": "R05",
    "title": "Course goals are unique",
    "checklist": "",
    "group": "reviewer",
    "order": 100,
    "description": (
        "Within the goals referenced by each course and across each "
        "curriculum, no two goals may share an abbreviation "
        "(case-insensitive) or an identical description (whitespace and "
        "letter case do not count). One warn "
        "per duplicate group; a single programme-scope pass when all goals "
        "are unique. Goals that no course references and that belong to a "
        "curriculum other than the snapshot's own are not compared."
    ),
}


def _norm(value) -> str:
    return re.sub(r"\s+", " ", "" if value is None else str(value)).strip().lower()


def run(ctx: ModelContext) -> list[Finding]:
    programme_name = ctx.programme().get("name", "")

    referencing: dict[str, list[str]] = {}
    for course, members in ctx.course_groups():
        for gid in ctx.group_goal_ids(members):
            referencing.setdefault(gid, []).append(course["id"])

    own = ctx.own_curriculum_ids()
    referenced = ctx.referenced_goal_ids()

    def other_curriculum(gid: str) -> bool:
        curriculum = ctx.goal_curriculum_ref(gid)
        return (bool(own) and bool(curriculum) and gid not in referenced
                and curriculum not in own)

    grouped: dict[tuple[str, str, str], list[str]] = {}
    for gid in sorted(ctx.goals(), key=lambda g: (len(g), g)):
        attrs = ctx.row_values(ctx.goals()[gid])
        curriculum = ctx.goal_curriculum_ref(gid)
        for criterion, raw in (("abbreviation", attrs.get("abbreviation")),
                               ("description", attrs.get("description_main")
                                or attrs.get("description"))):
            key = _norm(raw)
            if key:
                grouped.setdefault((curriculum, criterion, key), []).append(gid)

    merged: dict[tuple[str, ...], dict] = {}
    for (curriculum, criterion, key), gids in grouped.items():
        if len(gids) < 2 or all(other_curriculum(g) for g in gids):
            continue
        entry = merged.setdefault(tuple(gids), {"criteria": [], "values": [],
                                                "curriculum": curriculum})
        entry["criteria"].append(criterion)
        entry["values"].append(key)

    several_curricula = len({ctx.goal_curriculum_ref(g) for g in ctx.goals()}) > 1
    findings: list[Finding] = []
    for gids, entry in sorted(merged.items(), key=lambda kv: kv[0]):
        goals_evidence = []
        for gid in gids:
            attrs = ctx.row_values(ctx.goals()[gid])
            goals_evidence.append({
                "id": gid,
                "abbreviation": attrs.get("abbreviation"),
                "description": str(attrs.get("description_main")
                                   or attrs.get("description") or "")[:120],
                "referenced_by_courses": [
                    ctx.record(c).get("name") or c
                    for c in referencing.get(gid, []) if ctx.has_record(c)],
            })
        shared = set.intersection(*(set(referencing.get(g, [])) for g in gids))
        curriculum_name = (ctx.curriculum_name(entry["curriculum"])
                           if entry["curriculum"] else "")
        if len(shared) == 1:
            scope, scope_name = ctx.scope(ctx.record(next(iter(shared))))
            where = "within the goals of this course"
        else:
            scope, scope_name = "programme", programme_name
            where = "across the curriculum" + (
                f" {curriculum_name}" if several_curricula and curriculum_name else "")
        what = " and ".join(f"{c} {v!r}" for c, v in
                            zip(entry["criteria"], entry["values"]))
        evidence = {"criteria": entry["criteria"],
                    "duplicated_values": entry["values"],
                    "goals": goals_evidence}
        if curriculum_name:
            evidence["curriculum"] = curriculum_name
        findings.append(Finding(
            RULE["id"], "warn", scope, scope_name,
            f"duplicate {what} shared by {len(gids)} goals {where}: "
            + ", ".join(ctx.goal_label(g) for g in gids),
            evidence))

    if not findings and not ctx.goals():
        findings.append(Finding(
            RULE["id"], "na", "programme", programme_name,
            "this snapshot holds no goals, so there is nothing to compare",
            {"goals_checked": 0}))
    elif not findings:
        left_out = sum(1 for g in ctx.goals() if other_curriculum(g))
        compared = len(ctx.goals()) - left_out
        text = ("the snapshot's 1 goal has nothing to be compared with"
                if compared == 1 else
                f"no two of the {compared} goals compared share an abbreviation "
                "or a description within one curriculum (empty values are not "
                "compared)")
        if left_out:
            text += (f"; {left_out} unreferenced goal(s) of curricula other "
                     "than the snapshot's own were not compared")
        findings.append(Finding(
            RULE["id"], "pass", "programme", programme_name, text,
            {"goals_checked": compared, "goals_not_compared": left_out}))
    return findings
