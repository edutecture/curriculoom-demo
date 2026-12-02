from __future__ import annotations

from typing import Optional

from app import coverage
from app.reports.doc import ReportDoc, Row, Section
from app.reports.spec import ALL_RULES, ReportSpec
from app.store import archive
from app.validation import selection
from app.findings import finding_key
from app.reports.build_common import (
    _CHECKS_COLUMNS, _RULE_SORT_CACHE, _SUMMARY_STATUSES, _academic_year, _course_key, _detail,
    _load_rule_order, _programme_name,
)


def _checks_sections(spec: ReportSpec, view: dict, ack: dict,
                     hidden: Optional[dict] = None) -> list[Section]:
    wanted = {_course_key(c) for c in spec.course_codes}
    sections: list[Section] = []
    seen: set[str] = set()

    for course in view.get("courses", []):
        code = course.get("code") or course["course_id"]
        if wanted and _course_key(code) not in wanted:
            continue
        seen.add(_course_key(code))
        rows: list[Row] = []
        n_hidden = 0
        findings = sorted(
            course.get("findings", []),
            key=lambda f: _RULE_SORT_CACHE.get(f.get("rule_id"), (9, 999, "")))
        for f in findings:
            rid = f.get("rule_id") or ""
            if rid not in spec.rules:
                continue
            if (f.get("status") or "") not in spec.include_verdicts:
                continue
            key = finding_key(f)
            record = ack.get(code, {}).get((rid, key))
            acknowledged = record is not None
            if acknowledged and spec.hide_acknowledged:
                n_hidden += 1
                continue
            rows.append(Row(cells=(rid, str(f.get("status") or ""),
                                   str(f.get("message") or ""), _detail(f)),
                            status=str(f.get("status") or ""),
                            acknowledged=acknowledged,
                            ack_note=str((record or {}).get("note") or ""),
                            ref=key))
        if n_hidden and hidden is not None:
            hidden[code] = n_hidden
        sections.append(Section(
            key=code, title=f"{code} — {course.get('name') or code}",
            subtitle=(f"{n_hidden} acknowledged finding{'s' if n_hidden != 1 else ''} hidden"
                      if n_hidden else ""),
            columns=_CHECKS_COLUMNS, rows=tuple(rows)))

    for code in spec.course_codes:
        if _course_key(code) not in seen:
            seen.add(_course_key(code))
            sections.append(Section(
                key=code, title=code,
                note="This course is not present in this snapshot."))
    return sections


def _is_scope_note(f: dict) -> bool:
    return (f.get("scope") == "programme" and f.get("status") == "manual"
            and "goals_skipped" in (f.get("evidence") or {}))


def _scope_note_section(view: dict, spec: ReportSpec) -> Optional[Section]:
    rows = []
    for f in view.get("unattributed", []):
        rid = f.get("rule_id") or ""
        if rid not in spec.rules:
            continue
        if (f.get("status") or "") not in spec.include_verdicts:
            continue
        if _is_scope_note(f) and not spec.include_scope_notes:
            continue
        rows.append(Row(cells=(rid, str(f.get("status") or ""),
                               str(f.get("message") or ""), _detail(f)),
                        status=str(f.get("status") or "")))
    if not rows:
        return None
    return Section(key="programme", title="Programme-level notes",
                   columns=_CHECKS_COLUMNS, rows=tuple(rows))


def _summary(sections: list[Section]) -> tuple[tuple[str, ...], tuple[Row, ...]]:
    columns = ("Course",) + _SUMMARY_STATUSES
    rows = []
    for s in sections:
        if s.note:
            continue
        counts = {k: 0 for k in _SUMMARY_STATUSES}
        for r in s.rows:
            if r.status in counts:
                counts[r.status] += 1
        rows.append(Row(cells=(s.key,) + tuple(str(counts[k])
                                               for k in _SUMMARY_STATUSES)))
    return columns, tuple(rows)


def _build_checks(spec: ReportSpec) -> ReportDoc:
    from app.report import courses_view
    from app.store import overrides

    dump = archive.get_dump(spec.snapshot_a)
    assert dump is not None
    model, report = dump.model(), dump.validation()
    _load_rule_order(report)
    view = courses_view(model, report)

    ay = _academic_year(dump, model)
    ack: dict[str, dict] = {}
    for course in view.get("courses", []):
        code = course.get("code") or ""
        if code and ay:
            try:
                ack[code] = {k: v for k, v in overrides.overrides_for(ay, code).items()
                             if v.get("active")}
            except Exception:   # noqa: BLE001 — the store is optional at read time
                ack[code] = {}

    hidden: dict[str, int] = {}
    sections = _checks_sections(spec, view, ack, hidden)
    note_section = _scope_note_section(view, spec)
    if note_section is not None:
        sections.append(note_section)

    columns, summary_rows = _summary(sections)
    ran = set(selection.run_ids_of(report))
    left_out = sorted(((ALL_RULES & selection.selected_ids()) - spec.rules) & ran)
    not_run = sorted((ALL_RULES & selection.selected_ids()) - ran)
    switched_off = sorted(ALL_RULES - selection.selected_ids())
    excluded_parts = []
    if left_out:
        excluded_parts.append("left out by you: " + ", ".join(left_out))
    if not_run:
        excluded_parts.append("not run for this snapshot: " + ", ".join(not_run))
    if switched_off:
        excluded_parts.append("switched off in this installation: "
                              + ", ".join(switched_off))
    excluded = "; ".join(excluded_parts) or "none"
    scope = coverage.scope_note(dump.manifest())
    programme = _programme_name(model, dump)
    meta = (
        (("Data", archive.DEMO_NOTICE),) if dump.is_demo() else ()
    ) + (
        ("Snapshot", dump.dump_id),
        ("Snapshot taken", str((dump.manifest() or {}).get("started_at") or "")),
        ("Programme", programme),
        ("Academic year", ay),
        ("Courses", str(len([s for s in sections
                             if s.key != "programme" and not s.note]))),
        ("Excluded rules", excluded),
        ("Verdicts shown", ", ".join(sorted(spec.include_verdicts))),
    ) + ((("Scope", scope.replace("Scope: ", "", 1)),) if scope else ()) + (
        (("Acknowledged findings hidden", str(sum(hidden.values()))),)
        if spec.hide_acknowledged and hidden else ())
    title = f"Checks — {programme}" + (f" {ay}" if ay else "")
    return ReportDoc(title=title, kind="checks", meta=meta,
                     summary_columns=columns, summary_rows=summary_rows,
                     sections=tuple(sections))


