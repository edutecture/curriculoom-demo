from __future__ import annotations

from typing import Optional

from app.validation.context import ModelContext
from app.validation.cells import id_list
from app.diff.assessments import _paired_assessments
from app.diff.ilo_links import _ilo_entry


def _side_goal_abbrs(ctx: Optional[ModelContext],
                     course: Optional[dict]) -> list[str]:
    if ctx is None or course is None:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for gid in ctx.course_goal_ids(course):
        goal = ctx.goals().get(gid) or {}
        abbr = ctx.row_values(goal).get("abbreviation") or f"goal {gid}"
        if abbr not in seen:
            seen.add(abbr)
            out.append(abbr)
    return out


def _ilo_column(entry: dict) -> str:
    scope = entry["key"].split("|", 1)[0] if entry["foreign"] else ""
    return f"{entry['abbr']} ({scope})" if scope else entry["abbr"]


def _side_goal_ilos(ctx: Optional[ModelContext],
                    course: Optional[dict]) -> dict[str, list[str]]:
    if ctx is None or course is None:
        return {}
    out: dict[str, list[str]] = {}
    for gid in ctx.course_goal_ids(course):
        goal = ctx.goals().get(gid) or {}
        abbr = ctx.row_values(goal).get("abbreviation") or f"goal {gid}"
        ilos = out.setdefault(abbr, [])
        for iid in id_list(goal.get("ilo_ids")):
            name = _ilo_column(_ilo_entry(ctx, iid))
            if name not in ilos:
                ilos.append(name)
    return out


def _side_assessed_goals(ctx: Optional[ModelContext], course: Optional[dict],
                         named: list[tuple[str, dict]]) -> dict[str, list[str]]:
    if ctx is None or course is None:
        return {}
    out: dict[str, list[str]] = {}
    order_index = {
        a: i for i, a in enumerate(_side_goal_abbrs(ctx, course))}
    for name, a in named:
        goals: list[str] = []
        for gid in ctx.assessed_goal_ids(a):
            goal = ctx.goals().get(gid) or {}
            abbr = ctx.row_values(goal).get("abbreviation") or f"goal {gid}"
            if abbr not in goals:
                goals.append(abbr)
        out[name] = sorted(goals, key=lambda g: (order_index.get(g, 1 << 30), g))
    return out


def _merge_columns(b_side: list[str], a_side: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for x in b_side + a_side:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def _cell_state(in_a: bool, in_b: bool) -> str:
    if in_a and in_b:
        return "coupled"
    if in_b:
        return "added"
    if in_a:
        return "removed"
    return ""


def course_coupling_diff(ctx_a: Optional[ModelContext], course_a: Optional[dict],
                         ctx_b: Optional[ModelContext],
                         course_b: Optional[dict]) -> dict:
    a_goals = _side_goal_abbrs(ctx_a, course_a)
    b_goals = _side_goal_abbrs(ctx_b, course_b)
    goal_columns = _merge_columns(b_goals, a_goals)
    a_set, b_set = set(a_goals), set(b_goals)

    goal_rows = []
    for abbr in goal_columns:
        in_a, in_b = abbr in a_set, abbr in b_set
        goal_rows.append({
            "label": abbr,
            "status": ("unchanged" if in_a and in_b
                       else "added" if in_b else "removed"),
            "in_a": in_a,
            "in_b": in_b,
        })

    a_ilos = _side_goal_ilos(ctx_a, course_a)
    b_ilos = _side_goal_ilos(ctx_b, course_b)
    ilo_columns = _merge_columns(
        [i for g in b_goals for i in b_ilos.get(g, [])],
        [i for g in a_goals for i in a_ilos.get(g, [])])

    goals_matrix: list[dict] = []
    for row in goal_rows:
        abbr = row["label"]
        a_i = set(a_ilos.get(abbr, [])) if row["in_a"] else set()
        b_i = set(b_ilos.get(abbr, [])) if row["in_b"] else set()
        goals_matrix.append({
            **row,
            "cells": {i: _cell_state(i in a_i, i in b_i) for i in ilo_columns},
        })

    named_a, named_b = _paired_assessments(ctx_a, course_a, ctx_b, course_b)
    a_ass = _side_assessed_goals(ctx_a, course_a, named_a)
    b_ass = _side_assessed_goals(ctx_b, course_b, named_b)
    declared = set(goal_columns)
    undeclared = _merge_columns(
        [g for goals in b_ass.values() for g in goals if g not in declared],
        [g for goals in a_ass.values() for g in goals if g not in declared])
    column_of = {g: g for g in goal_columns}
    column_of.update({g: f"{g} (not a goal of this course)" for g in undeclared})
    assessed_columns = goal_columns + undeclared
    assess_names = _merge_columns(list(b_ass), list(a_ass))
    assessments_matrix: list[dict] = []
    for name in assess_names:
        in_a, in_b = name in a_ass, name in b_ass
        a_g = set(a_ass.get(name, [])) if in_a else set()
        b_g = set(b_ass.get(name, [])) if in_b else set()
        assessments_matrix.append({
            "label": name,
            "status": ("unchanged" if in_a and in_b
                       else "added" if in_b else "removed"),
            "cells": {column_of[g]: _cell_state(g in a_g, g in b_g)
                      for g in assessed_columns},
        })

    return {
        "goals": {"columns": ilo_columns, "rows": goals_matrix},
        "assessments": {"columns": [column_of[g] for g in assessed_columns],
                        "rows": assessments_matrix},
    }


