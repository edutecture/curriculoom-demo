from __future__ import annotations


from app.validation.context import ModelContext
from app.validation.cells import id_list
from app.validation.engine import STATUSES, worst


def _goal_text(attrs: dict) -> str:
    return attrs.get("description_main") or attrs.get("description") or ""


def _by_status(statuses) -> dict:
    counts = {s: 0 for s in STATUSES}
    for s in statuses:
        if s in counts:
            counts[s] += 1
    return {k: v for k, v in counts.items() if v}


def courses_view(model: dict, report: dict) -> dict:
    ctx = ModelContext(model)

    rule_title = {r["id"]: r.get("title", r["id"]) for r in report.get("rules", [])}
    rule_group = {r["id"]: (r.get("group") or "reviewer")
                  for r in report.get("rules", [])}
    rule_order = {r["id"]: r["order"] for r in report.get("rules", [])
                  if isinstance(r.get("order"), int)}

    course_ids = [c for c in ctx.course_ids() if ctx.has_record(c)]
    course_id_set = set(course_ids)

    per_course: dict[str, list[dict]] = {cid: [] for cid in course_ids}
    unattributed: list[dict] = []

    goal_to_courses: dict[str, list[str]] = {}
    for cid in course_ids:
        for gid in ctx.course_goal_ids(ctx.record(cid)):
            goal_to_courses.setdefault(gid, []).append(cid)

    for rule in report.get("rules", []):
        for f in rule.get("findings", []):
            rid = f.get("rule_id", rule.get("id"))
            record = {
                "rule_id": rid,
                "rule_title": rule_title.get(rid, rule.get("title", "")),
                "rule_group": rule_group.get(rid, "reviewer"),
                "rule_order": rule_order.get(rid, 999),
                "status": f.get("status"),
                "scope": f.get("scope"),
                "scope_name": f.get("scope_name"),
                "message": f.get("message"),
                "evidence": f.get("evidence", {}),
            }
            targets = _attribute(ctx, f.get("scope", ""), course_id_set,
                                 goal_to_courses)
            if not targets:
                unattributed.append(record)
                continue
            for cid in targets:
                per_course[cid].append(dict(record))

    courses = []
    for cid in course_ids:
        record = ctx.record(cid)
        findings = per_course[cid]
        courses.append({
            "course_id": cid,
            "code": _course_code(ctx.value(record, "course_code")),
            "name": record.get("name") or cid,
            "worst": worst(r["status"] for r in findings),
            "by_status": _by_status(r["status"] for r in findings),
            "findings": findings,
        })

    return {"courses": courses, "unattributed": unattributed}


def _course_code(value):
    if value is None:
        return None
    return str(value).strip() or None


def _attribute(ctx: ModelContext, scope: str, course_ids: set,
               goal_to_courses: dict) -> list[str]:
    if not scope or ":" not in scope:
        return []
    kind, _, sid = scope.partition(":")
    if kind == "course":
        return [sid] if sid in course_ids else []
    if kind == "assessment":
        record = ctx.record(sid)
        if not record:
            return []
        owner = ctx.course_of(record)
        return [owner["id"]] if owner and owner["id"] in course_ids else []
    if kind == "goal":
        return list(goal_to_courses.get(sid, []))
    return []


def cilo_ilo_matrix(model: dict, course: dict) -> dict:
    ctx = ModelContext(model)

    assessments = ctx.assessments_of(course)
    assessed_by: dict[str, list[str]] = {}
    for a in assessments:
        name = a.get("name") or a["id"]
        for gid in ctx.assessed_goal_ids(a):
            lst = assessed_by.setdefault(gid, [])
            if name not in lst:
                lst.append(name)

    coupling: dict[str, set[str]] = {}

    rows = []
    col_order: list[str] = []
    orphan_order: list[str] = []
    seen_col: set[str] = set()
    seen_orphan: set[str] = set()

    for gid in ctx.course_goal_ids(course):
        goal = ctx.goals().get(gid) or {}
        attrs = ctx.row_values(goal)
        ilo_ids = id_list(goal.get("ilo_ids"))
        resolved = [i for i in ilo_ids if i in ctx.ilos()]
        missing = [i for i in ilo_ids if i not in ctx.ilos()]
        coupling[gid] = set(resolved)

        for i in resolved:
            if i not in seen_col:
                seen_col.add(i)
                col_order.append(i)
        for i in missing:
            if i not in seen_orphan:
                seen_orphan.add(i)
                orphan_order.append(i)

        assessors = assessed_by.get(gid, [])
        rows.append({
            "goal_id": gid,
            "abbr": attrs.get("abbreviation") or gid,
            "description": _goal_text(attrs),
            "ilo_ids": ilo_ids,
            "missing_ilo_ids": missing,
            "assessed_by": assessors,
            "uncoupled": not resolved,
            "unassessed": not assessors,
        })

    cols = []
    for iid in col_order:
        attrs = ctx.row_values(ctx.ilos().get(iid))
        cols.append({
            "ilo_id": iid,
            "abbr": attrs.get("abbreviation") or iid,
            "description": _goal_text(attrs),
        })

    def couples(goal_id: str, ilo_id: str) -> bool:
        return str(ilo_id) in coupling.get(goal_id, set())

    return {
        "rows": rows,
        "cols": cols,
        "orphan_ilo_ids": orphan_order,
        "couples": couples,
    }


def _ilo_columns(model: dict) -> list[dict]:
    from app import diff
    ctx = ModelContext(model)
    cols = []
    used: set[str] = set()
    held = list(ctx.ilos().items())
    for n, (iid, ilo) in enumerate(held, start=1):
        attrs = ctx.row_values(ilo)
        abbr = str(attrs.get("abbreviation") or "").strip()
        if abbr:
            head = abbr if "ilo" in abbr.lower() else f"ILO-{abbr}"
        else:
            head = f"ILO-{n}"
        other = diff._curriculum_scope(ctx, str(attrs.get("curriculum_ref") or ""))
        if other:
            head = f"{head} ({other})"
        while head in used:
            head = f"{head} [{iid}]"
        used.add(head)
        cols.append({"ilo_id": str(iid), "header": head})
    return cols


def _assessment_purpose(record: dict) -> str:
    labels = [(l or "").strip().lower()
              for l in ((record.get("fields") or {})
                        .get("assessment_purpose", {})
                        .get("labels") or []) if l]
    if labels and all(l == labels[0] for l in labels) and labels[0] in (
            "formative", "summative"):
        return labels[0]
    return "unspecified"


def _goal_ilo_ids(model: dict) -> dict:
    return {gid: id_list((g or {}).get("ilo_ids"))
            for gid, g in ModelContext(model).goals().items()}


def assessments_per_ilo(model: dict) -> dict:
    ctx = ModelContext(model)
    cols = _ilo_columns(model)
    known = {c["ilo_id"] for c in cols}
    goal_ilos = _goal_ilo_ids(model)

    seen: dict[str, dict[str, set[str]]] = {}
    for aid in ctx.assessment_ids():
        record = ctx.record(aid)
        if not record:
            continue
        kind = _assessment_purpose(record)
        reached = seen.setdefault(kind, {})
        for gid in ctx.assessed_goal_ids(record):
            for iid in goal_ilos.get(gid, []):
                if iid in known:
                    reached.setdefault(iid, set()).add(aid)

    rows = [{"purpose": kind,
             "counts": [len(seen.get(kind, {}).get(c["ilo_id"], ()))
                        for c in cols]}
            for kind in ("formative", "summative", "unspecified")
            if kind != "unspecified" or any(seen.get(kind, {}).values())]
    return {"columns": cols, "rows": rows}


def ilo_course_coverage(model: dict) -> dict:
    ctx = ModelContext(model)
    cols = _ilo_columns(model)
    goal_ilos = _goal_ilo_ids(model)

    rows = []
    for cid in ctx.course_ids():
        record = ctx.record(cid)
        if not record:
            continue
        reached: set[str] = set()
        for gid in ctx.course_goal_ids(record):
            reached.update(goal_ilos.get(gid, []))
        rows.append({
            "code": ctx.value(record, "course_code") or "",
            "name": record.get("name") or cid,
            "cells": ["TRUE" if c["ilo_id"] in reached else "FALSE"
                      for c in cols],
        })
    return {"columns": cols, "rows": rows}
