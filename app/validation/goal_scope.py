from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.validation.context import ModelContext


def referenced_goal_ids(ctx: "ModelContext") -> set:
    if ctx._referenced_goal_ids is None:
        ids: set = set()
        for course in ctx.courses():
            ids.update(ctx.course_goal_ids(course))
        for assessment in ctx.assessments():
            ids.update(ctx.assessed_goal_ids(assessment))
        ctx._referenced_goal_ids = ids
    return ctx._referenced_goal_ids


def unreferenced_goal_ids(ctx: "ModelContext") -> list:
    referenced = ctx.referenced_goal_ids()
    return sorted(g for g in ctx.goals() if g not in referenced)


def curriculum_name(ctx: "ModelContext", curriculum_ref: Any) -> str:
    cid = str(curriculum_ref) if curriculum_ref else ""
    if not cid:
        return "unknown curriculum"
    c = ctx.curricula().get(cid) or {}
    return c.get("abbreviation") or c.get("name") or c.get("description") or cid


def goal_curriculum_ref(ctx: "ModelContext", gid: str) -> str:
    attrs = ctx.row_values(ctx.goals().get(gid))
    cid = attrs.get("curriculum_ref")
    return str(cid) if cid else ""


def own_curriculum_ids(ctx: "ModelContext") -> set:
    counts: dict = {}
    for gid in ctx.referenced_goal_ids():
        cid = ctx.goal_curriculum_ref(gid)
        if cid:
            counts[cid] = counts.get(cid, 0) + 1
    if not counts:
        return set()
    top = max(counts.values())
    return {cid for cid, n in counts.items() if n == top}


def goal_scope_evidence(ctx: "ModelContext") -> dict:
    skipped = ctx.unreferenced_goal_ids()
    own_ids = ctx.own_curriculum_ids()
    by_curriculum: dict = {}
    own_goals: list = []
    other_curriculum_goals: list = []
    unnamed_goals: list = []
    for gid in skipped:
        cid = ctx.goal_curriculum_ref(gid)
        name = ctx.curriculum_name(cid)
        by_curriculum[name] = by_curriculum.get(name, 0) + 1
        if cid in own_ids:
            own_goals.append(gid)
        elif own_ids and not cid:
            unnamed_goals.append(gid)
        else:
            other_curriculum_goals.append(gid)
    evidence = {
        "goals_in_dump": len(ctx.goals()),
        "goals_linked": len(ctx.referenced_goal_ids()),
        "goals_judged": len(ctx.goals()) - len(skipped),
        "goals_skipped": len(skipped),
        "skipped_by_curriculum": dict(sorted(by_curriculum.items(),
                                             key=lambda kv: (-kv[1], kv[0]))),
        "own_curricula": sorted(ctx.curriculum_name(c) for c in own_ids),
        "goals_skipped_own_curriculum": len(own_goals),
        "goals_skipped_other_curricula": len(other_curriculum_goals),
        "skipped_own_curriculum_goal_ids": own_goals,
        "skipped_goal_ids": skipped[:50],
    }
    if unnamed_goals:
        evidence["goals_skipped_no_curriculum"] = len(unnamed_goals)
    return evidence
