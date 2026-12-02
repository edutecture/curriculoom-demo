from __future__ import annotations

from app.reports.doc import Row, Section
from app.validation.context import ModelContext


_RULE_SORT_CACHE: dict[str, tuple] = {}

_GROUP_RANK = {"reviewer": 0, "consistency": 1}

_CHECKS_COLUMNS = ("Rule", "Status", "Finding", "Detail")
_SUMMARY_STATUSES = ("fail", "warn", "manual", "pass", "na", "error")

_DIFF_SUMMARY_COLUMNS = ("Course", "Changes", "State")

_PROGRAMME_SUMMARY_KEY = "programme-summary"
_PROGRAMME_SUMMARY_TITLE = "Programme summary"
_PROGRAMME_SUMMARY_COLUMNS = ("Course", "Assessments", "Assessment details",
                              "Assessed goals", "Goal\u2013ILO links", "Goals",
                              "Fields")
_NONE_MARK = "\u2014"
_PLUS_MARK = "+"
_MINUS_MARK = "\u2212"


def _directional_counts(added: int, removed: int) -> str:
    parts = []
    if added:
        parts.append(f"{added}{_PLUS_MARK}")
    if removed:
        parts.append(f"{removed}{_MINUS_MARK}")
    return " ".join(parts) or _NONE_MARK


def _matrix_change_counts(matrix: dict) -> tuple[int, int, int, int]:
    rows_added = rows_removed = cells_added = cells_removed = 0
    for r in matrix.get("rows", ()):
        status = str(r.get("status") or "")
        if status == "added":
            rows_added += 1
        elif status == "removed":
            rows_removed += 1
        for state in (r.get("cells") or {}).values():
            if state == "added":
                cells_added += 1
            elif state == "removed":
                cells_removed += 1
    return rows_added, rows_removed, cells_added, cells_removed


def _programme_summary_row(entry: dict, d: dict) -> Row:
    coupling = d.get("coupling") or {}
    a_ass, r_ass, a_links, r_links = _matrix_change_counts(
        coupling.get("assessments") or {})
    a_goals, r_goals, a_ilos, r_ilos = _matrix_change_counts(
        coupling.get("goals") or {})
    fields = sum(1 for f in d.get("fields", ()) if f.get("changed"))
    details = sum(1 for a in d.get("assessments_diff", ())
                  if a.get("status") == "changed")
    status = str(entry.get("status") or "")
    tag = (f" {_PLUS_MARK}" if status == "added"
           else f" {_MINUS_MARK}" if status == "removed" else "")
    return Row(
        cells=(f"{entry['code']}{tag}",
               _directional_counts(a_ass, r_ass),
               str(details) if details else _NONE_MARK,
               _directional_counts(a_links, r_links),
               _directional_counts(a_ilos, r_ilos),
               _directional_counts(a_goals, r_goals),
               str(fields) if fields else _NONE_MARK),
        change_kind=status)


def _programme_summary_section(courses: list[dict],
                               diffs: dict[str, dict]) -> Section:
    rows = [_programme_summary_row(e, diffs[e["code"]]) for e in courses]
    return Section(key=_PROGRAMME_SUMMARY_KEY, title=_PROGRAMME_SUMMARY_TITLE,
                   columns=_PROGRAMME_SUMMARY_COLUMNS, rows=tuple(rows))


def finding_key_of(section: Section, row: Row) -> str:
    return row.ref


def _course_periods(model: dict) -> dict[str, tuple[str, str, str]]:
    ctx = ModelContext(model)
    out: dict[str, tuple[str, str, str]] = {}
    for nid, node in ctx.outline().items():
        if ctx.row_kind(node) != "course":
            continue
        out[str(nid)] = (str(node.get("year") or ""),
                         str(node.get("semester") or ""),
                         str(node.get("block") or ""))
    return out


def _academic_year(dump, model: dict) -> str:
    try:
        from app.diff import dump_academic_year
        return dump_academic_year(dump, model) or ""
    except Exception:      # noqa: BLE001 — a missing diff module is not fatal
        return str((dump.manifest() or {}).get("academic_year") or "")


def _programme_name(model: dict, dump) -> str:
    return (ModelContext(model).programme_name()
            or (((dump.manifest() or {}).get("programme") or {}).get("name"))
            or dump.dump_id)


def _load_rule_order(report: dict) -> None:
    _RULE_SORT_CACHE.clear()
    for rule in report.get("rules", []):
        group = _GROUP_RANK.get(rule.get("group") or "reviewer", 9)
        order = rule["order"] if isinstance(rule.get("order"), int) else 999
        _RULE_SORT_CACHE[rule["id"]] = (group, order, rule["id"])


def _detail(f: dict) -> str:
    ev = f.get("evidence") or {}
    parts = []
    for key, value in ev.items():
        if isinstance(value, (dict, list)):
            continue
        parts.append(f"{key}: {value}")
        if len(parts) == 3:
            break
    return "; ".join(parts)


def _course_key(code) -> str:
    from app.diff import course_key
    return course_key(code)

