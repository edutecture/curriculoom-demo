from __future__ import annotations

import re
from datetime import datetime, timezone

from app.store import archive
from app.validation.context import ModelContext


_YEAR_RE = re.compile(r"(?:19|20)\d{2}|\d{2}\s*[-/]\s*\d{2}|\D\d{2}$")
_AY_LABEL = re.compile(r"^\d{4}-\d{4}$")


def _has_year(label: str) -> bool:
    return bool(_YEAR_RE.search(label.strip()))


def _academic_year_by_programme() -> dict[str, str]:
    years: dict[str, set[str]] = {}
    for d in archive.list_dumps():
        man = d.manifest() or {}
        pid = str(man.get("programme_id") or "")
        ay = str(man.get("academic_year") or "").strip()
        if pid and ay:
            years.setdefault(pid, set()).add(ay)
    return {pid: next(iter(found)) for pid, found in years.items()
            if len(found) == 1}


def snapshot_year(model: dict) -> str:
    ctx = ModelContext(model)
    curricula = ctx.curricula()
    prog = ctx.programme()
    labels: list[str] = []
    for cid in prog.get("curricula") or []:
        c = curricula.get(str(cid)) or {}
        label = c.get("abbreviation") or c.get("description")
        if label and _has_year(str(label)) and str(label) not in labels:
            labels.append(str(label))
    return ", ".join(labels)


def dump_academic_year(dump: "archive.Dump", model: dict) -> str:
    man = dump.manifest() or {}
    ay = man.get("academic_year")
    if ay:
        return str(ay)
    pid = str(man.get("programme_id") or "")
    if pid:
        sibling = _academic_year_by_programme().get(pid)
        if sibling:
            return sibling
    return snapshot_year(model)


def _model_of(dump: "archive.Dump") -> dict:
    model = dump.model()
    if not model:
        raise ValueError(f"snapshot {dump.dump_id} has no model, so it cannot "
                         "be compared")
    return model


def _snapshot_meta(dump: "archive.Dump", model: dict) -> tuple[str, str, str]:
    man = dump.manifest()
    when = man.get("started_at") or model.get("built_at") or ""
    stored = man.get("programme")
    programme = (ModelContext(model).programme_name()
                 or (stored.get("name") if isinstance(stored, dict) else stored)
                 or "")
    return when, str(programme), dump_academic_year(dump, model)


def _is_later(when_a: str, when_b: str) -> bool:
    try:
        ta, tb = datetime.fromisoformat(when_a), datetime.fromisoformat(when_b)
    except ValueError:
        return when_a > when_b
    if ta.tzinfo is None:
        ta = ta.replace(tzinfo=timezone.utc)
    if tb.tzinfo is None:
        tb = tb.replace(tzinfo=timezone.utc)
    return ta > tb


def _moment(when: str) -> tuple:
    try:
        t = datetime.fromisoformat(when)
    except ValueError:
        return (0, 0.0, when)
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return (1, t.timestamp(), when)


def sides_reversed(a: dict, b: dict) -> bool:
    ya = str(a.get("year") or "").strip()
    yb = str(b.get("year") or "").strip()
    if ya != yb and _AY_LABEL.match(ya) and _AY_LABEL.match(yb):
        return ya > yb
    if ya == yb:
        wa, wb = str(a.get("when") or ""), str(b.get("when") or "")
        if (wa and wb and a.get("snapshot_id") != b.get("snapshot_id")):
            return _is_later(wa, wb)
    return False


def _side_labels(a: dict, b: dict) -> tuple[str, str]:
    ya = str(a.get("year") or "").strip() or "unknown year"
    yb = str(b.get("year") or "").strip() or "unknown year"
    if a.get("snapshot_id") and a.get("snapshot_id") == b.get("snapshot_id"):
        return (f"OLD :: {ya} · same snapshot", f"NEW :: {yb} · same snapshot")
    if ya == yb:
        wa, wb = str(a.get("when") or ""), str(b.get("when") or "")
        if wa and wb and wa != wb:
            a_first = _is_later(wb, wa)
            return (f"OLD :: {ya} · {'earlier' if a_first else 'later'} snapshot",
                    f"NEW :: {yb} · {'later' if a_first else 'earlier'} snapshot")
    return (f"OLD :: {ya}", f"NEW :: {yb}")


