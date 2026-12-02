from __future__ import annotations

import json

from app.validation.context import ModelContext
from app.validation.cells import as_text, is_filled
from app.web.backends import field_display_name


def _render_cell(ctx: ModelContext, record: dict, field_key: str, cell: dict) -> dict:
    ftype = cell.get("type")
    value = cell.get("value")
    defn = ctx.catalogue_entry(ctx.cell_field_id(cell) or "")
    if field_display_name is None:  # pragma: no cover — import fallback
        name = cell.get("name") or field_key
    else:
        name = field_display_name(ctx, record, field_key)
    row = {
        "field_key": field_key,
        "name": name,
        "type": ftype,
        "tooltip": defn.get("tooltip") or "",
        "required": bool(defn.get("required")),
        "missing": False,
        "kind": "plain",
        "text": "",
        "chips": [],
    }
    if ftype == "section":
        row["kind"] = "section"
        return row
    row["missing"] = field_key in ctx.required_missing(record)
    if not is_filled(value):
        row["kind"] = "empty"
    elif ftype == "option-list":
        row["kind"] = "plain"
        row["text"] = ", ".join(ctx.labels(record, field_key)
                                or [str(v) for v in (value or [])])
    elif ftype == "goal-link":
        row["kind"] = "goals"
        row["chips"] = [ctx.goal_label(g) for g in ctx.goal_ids_of(record, field_key)]
    elif ftype == "long-text":
        row["kind"] = "doc"
        row["text"] = as_text(value)
    elif isinstance(value, list):
        row["kind"] = "plain"
        row["text"] = ", ".join(str(v) for v in value)
    else:
        row["kind"] = "plain"
        row["text"] = str(value)
    return row


def _assessment_summary(ctx: ModelContext, course: dict) -> list[dict]:
    rows = []
    for a in ctx.assessments_of(course):
        rows.append({
            "id": a["id"],
            "name": a.get("name") or a["id"],
            "weight": ctx.value(a, "assessment_weight_percent") or "—",
            "implementation": ", ".join(ctx.labels(a, "assessment_implementation")) or "—",
            "purpose": ", ".join(ctx.labels(a, "assessment_purpose")) or "—",
            "mandatory": ", ".join(ctx.labels(a, "mandatory_for_final_grade")) or "—",
            "resit": ", ".join(ctx.labels(
                a, "resit_opportunity")) or "—",
            "min_grade": ", ".join(ctx.labels(a, "minimum_grade")) or "—",
            "n_goals": len(ctx.assessed_goal_ids(a)),
        })
    return rows

def _build_outline(model: dict) -> list[dict]:
    ctx = ModelContext(model)
    outline = ctx.outline()
    children: dict[str, list[dict]] = {}
    roots: list[dict] = []

    def vm(node: dict) -> dict:
        chips = [c for c in (
            f"year {node['year']}" if node.get("year") else "",
            f"sem {node['semester']}" if node.get("semester") else "",
            f"block {node['block']}" if node.get("block") else "",
        ) if c]
        return {
            "id": node["id"],
            "name": node.get("name") or node["id"],
            "kind": ctx.row_kind(node) or "?",
            "archived": bool(node.get("archived")),
            "repeat": bool(node.get("is_repeat")),
            "linkable": ctx.row_kind(node) in ("course", "assessment")
                        and ctx.has_record(node["id"]),
            "chips": chips,
            "children": [],
        }

    nodes = {nid: vm(n) for nid, n in outline.items()}
    for nid, node in outline.items():
        parent = str(node.get("parent") or "")
        if parent in nodes:
            children.setdefault(parent, []).append(nodes[nid])
        else:
            roots.append(nodes[nid])

    def order_key(n: dict) -> tuple:
        raw = outline.get(n["id"], {}).get("ordering")
        return (raw if isinstance(raw, (int, float)) else 1e9, int(n["id"]))

    for nid, kids in children.items():
        nodes[nid]["children"] = sorted(kids, key=order_key)
    return sorted(roots, key=order_key)

def _evidence_rows(evidence: dict) -> list[dict]:
    rows = []
    for key, val in (evidence or {}).items():
        if isinstance(val, (dict, list)) and any(
                isinstance(v, (dict, list))
                for v in (val.values() if isinstance(val, dict) else val)):
            rows.append({"key": key, "kind": "json",
                         "text": json.dumps(val, indent=2, ensure_ascii=False)})
        elif isinstance(val, dict):
            rows.append({"key": key, "kind": "text", "text": ", ".join(
                f"{k}: {v}" for k, v in val.items()) or "—"})
        elif isinstance(val, list):
            rows.append({"key": key, "kind": "text",
                         "text": ", ".join(str(v) for v in val) or "—"})
        else:
            rows.append({"key": key, "kind": "text",
                         "text": "—" if val in (None, "") else str(val)})
    return rows


