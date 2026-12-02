from __future__ import annotations

from typing import Any, Optional

from app import coverage, extensions
from app.store import archive
from app.validation.context import ModelContext
from app.validation.engine import group_label
from app.findings import finding_key, record_link
from app.years import sort_academic_years
from app.web.backends import _boilerplate, _copy_all, course_key, courses_view
from app.web.views.findings import (
    _ack_offered, _dump_year, _exclusion_lookup, _note_of, _worst_status,
)
from app.web.views.values import _evidence_rows, _render_cell


def _ref_links(field_key: str) -> list[dict]:
    try:
        return extensions.field_links(field_key)
    except Exception:  # noqa: BLE001 — a tooltip must never 500 a page
        return []


def _course_counts(course_rows: list[dict], state) -> dict:
    by_status: dict[str, int] = {}
    acknowledged: dict[str, int] = {}
    for entry in course_rows:
        for status, n in (entry.get("by_status") or {}).items():
            by_status[status] = by_status.get(status, 0) + n
        if state is None:
            continue
        for f in entry.get("findings") or []:
            rid = f.get("rule_id") or ""
            excluded, _prev = state(entry.get("code") or "", rid, finding_key(f))
            if excluded:
                status = f.get("status") or "na"
                acknowledged[status] = acknowledged.get(status, 0) + 1
    return {
        "by_status": by_status,
        "ack_fail": acknowledged.get("fail", 0),
        "ack_warn": acknowledged.get("warn", 0),
        "open_fail": max(0, by_status.get("fail", 0) - acknowledged.get("fail", 0)),
        "open_warn": max(0, by_status.get("warn", 0) - acknowledged.get("warn", 0)),
    }


_EMPTY_COUNTS = {"by_status": {}, "ack_fail": 0, "ack_warn": 0,
                 "open_fail": 0, "open_warn": 0}


def _courses_index(ay: str = "") -> tuple[list[dict], list[str]]:
    if not courses_view:
        return [], []
    newest: dict[str, dict] = {}
    per_year: dict[tuple, dict] = {}
    counts: dict[str, int] = {}
    years: set = set()
    states: dict[str, Any] = {}
    for dump in archive.list_dumps():
        if not dump.supported():
            continue
        model = dump.model()
        if not model:
            continue
        report = dump.validation() or {}
        has_val = bool(report.get("rules"))
        try:
            cv = courses_view(model, report)
        except Exception:  # noqa: BLE001 — a broken snapshot never breaks the list
            continue
        programme = ModelContext(model).programme_name() or "—"
        year = _dump_year(dump, model)
        if year:
            years.add(year)
        if has_val and year not in states:
            states[year] = _exclusion_lookup(year)
        grouped: dict[str, list[dict]] = {}
        written: dict[str, str] = {}
        for c in cv.get("courses", []):
            code = str(c.get("code") or c.get("course_id"))
            key = course_key(code) or code
            written.setdefault(key, code)
            grouped.setdefault(key, []).append(c)
        for key, course_rows in grouped.items():
            code = written[key]
            counts[key] = counts.get(key, 0) + 1
            row = {
                "key": key,
                "code": code,
                "name": course_rows[0].get("name") or code,
                "programme": programme,
                "year": year,
                "snapshot_id": dump.dump_id,
                "worst": _worst_status(e.get("worst") for e in course_rows) if has_val else None,
                "has_validation": has_val,
                "has_snapshot": True,
                **(_course_counts(course_rows, states.get(year)) if has_val
                   else dict(_EMPTY_COUNTS)),
            }
            newest.setdefault(key, row)
            if year:
                per_year.setdefault((key, year), row)
    years_sorted = sort_academic_years(years)

    rows = []
    if not ay:
        for key, base in newest.items():
            by_year = (per_year[(key, y)] for y in years_sorted if (key, y) in per_year)
            row = dict(next(by_year, base))
            row["snapshot_count"] = counts.get(key, 0)
            rows.append(row)
    else:
        for key, base in newest.items():
            hit = per_year.get((key, ay))
            row = dict(hit) if hit else {
                "key": key,
                "code": base["code"], "name": base["name"], "programme": base["programme"],
                "year": ay, "snapshot_id": None, "worst": None,
                "has_validation": False, "has_snapshot": False, **dict(_EMPTY_COUNTS),
            }
            row["snapshot_count"] = counts.get(key, 0)
            rows.append(row)
    return sorted(rows, key=lambda r: (-r["open_fail"], -r["open_warn"], r["code"])), \
        years_sorted


def _hide_when_no() -> dict:
    from app.validation import engine
    out: dict = {}
    for mod in engine.discover_rules():
        out.update(getattr(mod, "HIDE_WHEN_NO", None) or {})
    return out


def _course_field_rows(ctx: ModelContext, record: dict) -> list[dict]:
    hidden = {field_key for field_key, trigger in _hide_when_no().items()
              if ctx.is_yes(record, trigger) is False}
    rows = []
    for field_key, cell in (record.get("fields") or {}).items():
        if field_key in hidden:
            continue
        row = _render_cell(ctx, record, field_key, cell)
        row["links"] = _ref_links(field_key)
        rows.append(row)
    return rows


_ASSESSMENT_COLS = [
    ("Weight %", "assessment_weight_percent"),
    ("Implementation", "assessment_implementation"),
    ("Mandatory", "mandatory_for_final_grade"),
    ("Re-sit", "resit_opportunity"),
    ("Min grade", "minimum_grade"),
]


def _assessment_col_links() -> list[dict]:
    return [{"label": label, "links": _ref_links(field_key)}
            for label, field_key in _ASSESSMENT_COLS]


UNEVALUATED = "unchecked"


def _course_findings_by_rule(findings: list[dict], record_kinds: dict,
                             course_code: str = "", state=None,
                             all_rules: Optional[list[dict]] = None,
                             prev_verdicts: Optional[dict] = None,
                             ) -> list[dict]:
    groups: dict[str, dict] = {}
    order: list[str] = []
    for f in findings:
        rid = f.get("rule_id")
        if rid not in groups:
            groups[rid] = {"rule_id": rid, "rule_title": f.get("rule_title") or rid,
                           "group": f.get("rule_group") or "reviewer",
                           "group_label": group_label(f.get("rule_group") or ""),
                           "rule_order": f.get("rule_order")
                           if isinstance(f.get("rule_order"), int) else 999,
                           "evaluated": True,
                           "_statuses": [], "findings": []}
            order.append(rid)
        scope = f.get("scope") or ""
        groups[rid]["_statuses"].append(f.get("status"))
        fk = finding_key(f)
        excluded, prev_excluded = state(course_code, rid, fk) if (state and course_code) else (False, False)
        groups[rid]["findings"].append({
            **f,
            **dict(zip(("record_id", "record_kind"), record_link(scope, record_kinds))),
            "evidence_rows": _evidence_rows(f.get("evidence") or {}),
            "course_code": course_code,
            "finding_key": fk,
            "can_exclude": bool(course_code) and _ack_offered(
                f.get("status"), excluded),
            "excluded": excluded,
            "note": (_note_of(state, course_code, rid, fk)
                     if (excluded and course_code) else ""),
            "prev_excluded": prev_excluded,
            "prev_status": (prev_verdicts or {}).get((rid, fk), ""),
            "copy_text": _boilerplate(f) if _boilerplate else "",
        })
    out = []
    for rid in order:
        g = groups[rid]
        g["status"] = _worst_status(g.pop("_statuses"))
        out.append(g)
    for rule in all_rules or []:
        rid = rule.get("id")
        if not rid or rid in groups:
            continue
        programme_level = [
            {"status": f.get("status") or "", "message": f.get("message") or ""}
            for f in rule.get("findings") or []
            if isinstance(f, dict) and (f.get("scope") or "") == "programme"]
        out.append({"rule_id": rid, "rule_title": rule.get("title") or rid,
                    "group": rule.get("group") or "reviewer",
                    "group_label": group_label(rule.get("group") or ""),
                    "rule_order": rule.get("order")
                    if isinstance(rule.get("order"), int) else 999,
                    "status": UNEVALUATED, "evaluated": False, "findings": [],
                    "programme_level": programme_level})
    out.sort(key=lambda g: (g["rule_order"], g["rule_id"]))
    return out


def _course_copy_all(findings: list[dict], code: str, course: dict, year: str,
                     coverage_text: str = "") -> str:
    if not (_copy_all and findings):
        return ""
    label = " — ".join(str(part) for part in
                       (code, (course.get("name") or "").strip(), year) if part)
    return _copy_all(findings, label, coverage_text)


_compare_cache: tuple[tuple[tuple[str, int], ...], list[dict]] | None = None


def _scope_notes(a: str, b: str) -> list[dict]:
    out = []
    for side, sid in (("A", a), ("B", b)):
        dump = archive.get_dump(sid) if sid else None
        note = coverage.scope_note(dump.manifest()) if dump else ""
        if note:
            out.append({"side": side, "snapshot_id": sid, "note": note})
    return out


def _compare_options() -> list[dict]:
    global _compare_cache
    key = tuple((d.dump_id, d.path.stat().st_mtime_ns)
                for d in archive.list_dumps())
    if _compare_cache is not None and _compare_cache[0] == key:
        return [dict(row) for row in _compare_cache[1]]
    opts: list[dict] = []
    for dump in archive.list_dumps():
        try:
            m = dump.manifest()
            model = dump.model() or {}
            programme = (ModelContext(model).programme_name()
                         or (m.get("programme") or {}).get("name") or "—")
            opts.append({
                "snapshot_id": dump.dump_id,
                "programme": programme,
                "when": m.get("started_at") or m.get("finished_at") or "",
                "year": _dump_year(dump, model) if model else (m.get("academic_year") or ""),
            })
        except Exception:  # noqa: BLE001 — a broken snapshot never breaks the picker
            continue
    _compare_cache = (key, opts)
    return [dict(row) for row in opts]


