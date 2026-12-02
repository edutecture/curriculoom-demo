from __future__ import annotations

import re
from typing import Optional

from app.validation.context import ModelContext
from app.validation.cells import id_list
from app.diff.values import _goal_text, description_of


def _curriculum_scope(ctx: ModelContext, cid: str) -> str:
    own = ctx.own_curriculum_ids()
    if not cid or not own or cid in own:
        return ""
    c = ctx.curricula().get(cid) or {}
    label = str(c.get("description") or c.get("name") or f"curriculum {cid}")
    label = re.sub(r"\b(?:19|20)\d{2}\s*[-/]\s*(?:19|20)\d{2}\b", "", label)
    return " ".join(label.split()) or f"curriculum {cid}"


def _ilo_entry(ctx: ModelContext, iid: str) -> dict:
    iid = str(iid)
    ilo = ctx.ilos().get(iid)
    if ilo is None:
        return {"key": f"?{iid}", "abbr": f"ILO {iid}", "text": "",
                "curriculum": "", "foreign": False, "opaque": True}
    attrs = ctx.row_values(ilo)
    cid = str(attrs.get("curriculum_ref") or "")
    scope = _curriculum_scope(ctx, cid)
    abbr = attrs.get("abbreviation") or f"ILO {iid}"
    text = description_of(attrs)
    curriculum = ctx.curriculum_name(cid) if cid else ""
    if scope and scope not in curriculum:
        curriculum = f"{scope} — {curriculum}" if curriculum else scope
    return {"key": f"{scope}|{abbr}", "abbr": abbr, "text": text,
            "curriculum": curriculum,
            "foreign": bool(scope), "opaque": False}


def _coupling_map(ctx: Optional[ModelContext],
                  course: Optional[dict]) -> dict[str, dict]:
    if ctx is None or course is None:
        return {}
    out: dict[str, dict] = {}
    for gid in ctx.course_goal_ids(course):
        goal = ctx.goals().get(gid) or {}
        attrs = ctx.row_values(goal)
        abbr = attrs.get("abbreviation") or f"goal {gid}"
        entry = out.setdefault(abbr, {"text": _goal_text(ctx, gid), "ilos": []})
        seen = {e["key"] for e in entry["ilos"]}
        for iid in id_list(goal.get("ilo_ids")):
            e = _ilo_entry(ctx, iid)
            if e["key"] not in seen:
                seen.add(e["key"])
                entry["ilos"].append(e)
    return out


def _sort_key(abbr: str) -> tuple:
    parts = re.split(r"(\d+)", abbr.lower())
    return tuple((1, int(p)) if p.isdigit() else (0, p) for p in parts)


def ilo_coupling_diff(ctx_a: Optional[ModelContext], course_a: Optional[dict],
                      ctx_b: Optional[ModelContext], course_b: Optional[dict]) -> dict:
    a_map = _coupling_map(ctx_a, course_a)
    b_map = _coupling_map(ctx_b, course_b)
    rows: list[dict] = []
    counts = {"added": 0, "removed": 0, "changed": 0, "same": 0}
    any_opaque = False
    for abbr in sorted(set(a_map) | set(b_map), key=_sort_key):
        a = a_map.get(abbr)
        b = b_map.get(abbr)
        a_ilos = a["ilos"] if a else []
        b_ilos = b["ilos"] if b else []
        a_keys = {e["key"] for e in a_ilos}
        b_keys = {e["key"] for e in b_ilos}
        b_by_key = {e["key"]: e for e in b_ilos}
        merged: list[dict] = []
        for e in a_ilos:
            twin = b_by_key.get(e["key"]) if b is not None else None
            merged.append({**e, "op": "same" if twin else "del",
                           "text_a": e["text"], "curriculum_a": e["curriculum"],
                           "text_b": twin["text"] if twin else "",
                           "curriculum_b": twin["curriculum"] if twin else ""})
        for e in b_ilos:
            if a is None or e["key"] not in a_keys:
                merged.append({**e, "op": "ins",
                               "text_a": "", "curriculum_a": "",
                               "text_b": e["text"],
                               "curriculum_b": e["curriculum"]})
        merged.sort(key=lambda e: _sort_key(e["abbr"]))
        any_opaque = any_opaque or any(e["opaque"] for e in merged)
        if a is None:
            status = "added"
        elif b is None:
            status = "removed"
        elif a_keys != b_keys:
            status = "changed"
        else:
            status = "same"
        counts[status] += 1
        rows.append({
            "goal": abbr,
            "status": status,
            "in_a": a is not None,
            "in_b": b is not None,
            "a_text": a["text"] if a else "",
            "b_text": b["text"] if b else "",
            "ilos": merged,
            "a_ilos": [e["abbr"] for e in a_ilos],
            "b_ilos": [e["abbr"] for e in b_ilos],
            "uncoupled_a": a is not None and not a_ilos,
            "uncoupled_b": b is not None and not b_ilos,
        })
    reworded = sum(
        1 for r in rows
        if any(e["op"] == "same" and e["text_a"] != e["text_b"] for e in r["ilos"]))
    return {"rows": rows, "counts": counts, "any_opaque": any_opaque,
            "reworded": reworded}


