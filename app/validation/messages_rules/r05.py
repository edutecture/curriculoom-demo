from __future__ import annotations

from app.validation.messages_common import (
    _s,
    _join,
    _quoted,
    _cap,
    _BY_DATE,
)


def build(scope, scope_name, status, message, evidence):
    criteria = _join(evidence.get("criteria"), " and ") or "abbreviation or description"
    values = _quoted(evidence.get("duplicated_values"))
    goals = evidence.get("goals") or []
    rows = [g for g in goals if isinstance(g, dict)]
    names = [_s(g.get("abbreviation") or g.get("id")).strip() for g in rows]
    if len(set(names)) < len(names):
        names = [name + (f" (\"{_s(g.get('description')).strip()}\")"
                         if _s(g.get("description")).strip() else "")
                 for name, g in zip(names, rows)]
    labels = ", ".join(n for n in names if n)
    where = ("within the goals of " + scope_name
             if scope.startswith("course:") else "across the curriculum")
    shared = f"the same {criteria}" + (f" ({values})" if values else "")
    which = f": {labels}" if labels else ""
    return (
        f"{_cap(where)}, {len(goals) or 'several'} course goals share "
        f"{shared}{which}. Please give each goal a "
        "unique abbreviation and a distinct description so goals can be "
        f"referenced unambiguously {_BY_DATE}.")
