from __future__ import annotations

import re
from typing import Any, Optional

NONE_SELECTED = "none selected"


_MD_INLINE = re.compile(r"([\\`*_<>\[\]|])")


def _md_inline(text: str) -> str:
    return _MD_INLINE.sub(r"\\\1", " ".join(str(text).split()))


def _int(value: Any) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def scope_note(manifest: Optional[dict]) -> str:
    manifest = manifest or {}
    scope = manifest.get("scope") if isinstance(manifest.get("scope"), dict) else {}
    parts = [str(p).strip().lower() for p in (scope.get("semester"), scope.get("block")) if p]
    counts = manifest.get("counts") or {}
    in_scope = _int(counts.get("courses_in_scope"))
    total = _int(counts.get("courses_overall"))
    fewer = in_scope is not None and total is not None and in_scope < total
    if not parts and not fewer:
        return ""
    label = ", ".join(parts) or "part of the programme"
    tail = f" - {in_scope} of {total} courses" if in_scope is not None and total is not None else ""
    return f"Scope: {label}{tail}"


def scope_chip(manifest: Optional[dict]) -> str:
    note = scope_note(manifest)
    return note[len("Scope: "):] if note else ""


def with_scope(summary: Optional[dict], manifest: Optional[dict]) -> dict:
    out = dict(summary or {})
    note = scope_note(manifest)
    if note:
        out["scope"] = note
        out["scope_narrowed"] = True
    return out


def checks_state(report: Optional[dict]) -> dict:
    report = report or {}
    selected_now = report.get("rules_selected_now")
    return {"not_run": list(report.get("rules_not_run") or []),
            "none_selected": selected_now is not None and not selected_now}


def coverage_label(report: Optional[dict], manifest: Optional[dict] = None) -> str:
    state = checks_state(report)
    if state["none_selected"]:
        return NONE_SELECTED
    reasons = []
    if state["not_run"]:
        reasons.append(", ".join(state["not_run"]) + " not run")
    note = scope_note(manifest)
    if note:
        reasons.append(note.replace("Scope: ", "scope ", 1))
    return "partial: " + "; ".join(reasons) if reasons else "complete"


def notice(report: Optional[dict], manifest: Optional[dict] = None) -> str:
    state = checks_state(report)
    out = []
    if state["none_selected"]:
        out.append("**No checks are selected**, so nothing was validated and this "
                   "list is empty by construction. It does not mean the snapshot is clean.")
    elif state["not_run"]:
        out.append("**This list is partial.** "
                   + ", ".join(_md_inline(r) for r in state["not_run"])
                   + " " + ("was" if len(state["not_run"]) == 1 else "were")
                   + " not run for this snapshot; re-run validation before relying on it.")
    note = scope_note(manifest)
    if note:
        out.append(_md_inline(note) + ". Courses outside this scope are not covered.")
    return " ".join(out)
