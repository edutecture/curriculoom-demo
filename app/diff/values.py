from __future__ import annotations

from typing import Optional

from app import extensions
from app.validation.context import ModelContext


def _goal_abbr(ctx: ModelContext, goal_id: str) -> str:
    g = ctx.goals().get(goal_id)
    if not g:
        return f"goal {goal_id} (not in this snapshot)"
    return ctx.row_values(g).get("abbreviation") or f"goal {goal_id}"


def _goal_text(ctx: ModelContext, goal_id: str) -> str:
    g = ctx.goals().get(str(goal_id))
    if not g:
        return ""
    return description_of(ctx.row_values(g))


DESCRIPTION_KEYS = ("description_main", "description")


def description_of(attrs: dict) -> str:
    for k in DESCRIPTION_KEYS + extensions.text_fallbacks("description"):
        v = (attrs or {}).get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


_GOAL_EOL = "\n"


def _goal_block(goal_rows: list[dict]) -> str:
    return "".join(_format_goal(e) + _GOAL_EOL for e in goal_rows)


def _format_goal(entry: dict) -> str:
    return f"{entry['abbr']} — {entry['text']}" if entry["text"] else entry["abbr"]


def _aligned_goal_values(entries_a: list[dict], entries_b: list[dict],
                         set_like: bool = False) -> tuple[str, str]:
    if set_like:
        entries_a = sorted(entries_a, key=lambda e: e["abbr"].lower())
        entries_b = sorted(entries_b, key=lambda e: e["abbr"].lower())
    return _goal_block(entries_a), _goal_block(entries_b)


def resolve_value(ctx: ModelContext, record: dict, field_key: str) -> str:
    cell = ctx.cell(record, field_key)
    ctype = cell.get("type")
    if ctype == "option-list":
        return ", ".join(ctx.labels(record, field_key))
    if ctype == "goal-link":
        return _goal_block(goal_entries(ctx, record, field_key))
    if ctype == "long-text":
        return ctx.text(record, field_key)
    value = cell.get("value")
    return "" if value is None else str(value)


def _resolve_set(ctx: ModelContext, record: dict, field_key: str) -> str:
    parts = [p.strip() for p in resolve_value(ctx, record, field_key).split(",")
             if p.strip()]
    return ", ".join(sorted(parts, key=str.lower))


def value_pair(ctx_a: Optional[ModelContext], record_a: Optional[dict],
               ctx_b: Optional[ModelContext], record_b: Optional[dict],
               field_key: str, set_like: bool = False) -> tuple[str, str]:
    if "goal-link" in (_cell_type(ctx_a, record_a, field_key),
                                _cell_type(ctx_b, record_b, field_key)):
        return _aligned_goal_values(
            goal_entries(ctx_a, record_a, field_key) if ctx_a else [],
            goal_entries(ctx_b, record_b, field_key) if ctx_b else [],
            set_like=set_like)

    def one(ctx, record):
        if not ctx or not record:
            return ""
        return (_resolve_set(ctx, record, field_key) if set_like
                else resolve_value(ctx, record, field_key))

    return one(ctx_a, record_a), one(ctx_b, record_b)


def field_display_name(ctx: Optional[ModelContext], record: Optional[dict],
                       field_key: str) -> str:
    try:
        cell = ctx.cell(record or {}, field_key)  # type: ignore[union-attr]
    except Exception:  # noqa: BLE001 — a label must never break a render
        return field_key
    defn = ctx.catalogue_entry(ctx.cell_field_id(cell) or "")
    return str(defn.get("name") or cell.get("name") or field_key)


def _field_name(ctx: ModelContext, record: dict, field_key: str) -> str:
    return field_display_name(ctx, record, field_key)


def _diffable_fields(record: Optional[dict]) -> dict[str, dict]:
    if not record:
        return {}
    out = {}
    for field_key, cell in (record.get("fields") or {}).items():
        if cell.get("type") == "section":
            continue
        out[field_key] = cell
    return out


def _cell_type(ctx: Optional[ModelContext], record: Optional[dict],
               field_key: str) -> str:
    if ctx is None or record is None:
        return ""
    return str(ctx.cell(record, field_key).get("type") or "")


def goal_entries(ctx: ModelContext, record: Optional[dict],
                 field_key: str) -> list[dict]:
    if not record:
        return []
    return [{"abbr": _goal_abbr(ctx, gid), "text": _goal_text(ctx, gid)}
            for gid in ctx.goal_ids_of(record, field_key)]


def goal_pair(ctx_a: Optional[ModelContext], record_a: Optional[dict],
              ctx_b: Optional[ModelContext], record_b: Optional[dict],
              field_key: str, set_like: bool = False) -> dict:
    if "goal-link" not in (_cell_type(ctx_a, record_a, field_key),
                                    _cell_type(ctx_b, record_b, field_key)):
        return {"a_goals": [], "b_goals": []}
    a_entries = goal_entries(ctx_a, record_a, field_key) if ctx_a else []
    b_entries = goal_entries(ctx_b, record_b, field_key) if ctx_b else []
    if set_like:
        a_entries = sorted(a_entries, key=lambda e: e["abbr"].lower())
        b_entries = sorted(b_entries, key=lambda e: e["abbr"].lower())
    return {"a_goals": a_entries, "b_goals": b_entries}


