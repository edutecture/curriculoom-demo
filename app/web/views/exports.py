from __future__ import annotations

import csv
import io
import re
from typing import Optional
from urllib.parse import quote

from app import coverage
from app.store import archive
from app.store.archive import Dump
from app.validation.context import ModelContext
from app.validation.cells import is_filled
from app.web.backends import md_cell
from app.web.views.findings import _dump_year, _report_vm


def _md(text: str) -> str:
    if md_cell:
        return md_cell(text)
    return (text or "").replace("|", "\\|").replace("\r", " ").replace(
        "\n", " ").strip() or "—"


def _course_facts_by_code(model: dict) -> dict[str, dict]:
    facts: dict[str, dict] = {}
    ctx = ModelContext(model)
    for cid in ctx.course_ids():
        record = ctx.record(cid)
        if not record:
            continue
        code = str(ctx.value(record, "course_code") or "").strip()
        if not code or code in facts:
            continue
        ids = ctx.value(record, "coordinators")
        ids = ids if isinstance(ids, list) else ([ids] if is_filled(ids) else [])
        facts[code] = {"name": record.get("name") or cid,
                       "coordinator_ids": [str(i) for i in ids]}
    return facts


def _finding_rows(dump: Dump, status_filter: str = "") -> Optional[list[dict]]:
    vm = _report_vm(dump, status_filter=status_filter)
    if vm is None:
        return None
    facts = _course_facts_by_code(dump.model() or {})
    rows: list[dict] = []
    for rule in vm.get("rules", []):
        for f in rule.get("findings", []):
            code = f.get("course_code") or ""
            rid = f.get("rule_id") or rule.get("id") or ""
            about = facts.get(code) or {}
            evidence = f.get("evidence_rows") or []
            rows.append({
                "code": code,
                "course_name": about.get("name") or "",
                "coordinator_ids": ", ".join(about.get("coordinator_ids") or []),
                "rule_id": rid,
                "rule_title": rule.get("title") or "",
                "status": f.get("status") or "",
                "scope": f.get("scope") or "",
                "scope_name": f.get("scope_name") or "",
                "message": f.get("message") or "",
                "evidence": (f"{evidence[0]['key']}: {evidence[0]['text']}"
                             if evidence else ""),
                "acknowledged": bool(f.get("excluded")),
                "acknowledged_partly": (
                    [] if f.get("excluded") or len(f.get("course_codes") or []) < 2
                    else list(f.get("acknowledged_for") or [])),
                "shared_by": (list(f.get("course_codes") or [])
                              if len(f.get("course_codes") or []) > 1 else []),
                "acknowledgement_note": (f.get("note") or ""
                                         if f.get("excluded") else ""),
            })
    return rows


_CSV_COLUMNS = [
    ("code", "course_code"),
    ("course_name", "course_name"),
    ("coordinator_ids", "coordinator_ids_unresolved"),
    ("rule_id", "rule_id"),
    ("rule_title", "rule_title"),
    ("status", "status"),
    ("scope_name", "scope_name"),
    ("scope", "scope"),
    ("message", "message"),
    ("evidence", "first_evidence"),
    ("acknowledged", "acknowledged"),
    ("acknowledgement_note", "acknowledgement_note"),
    ("coverage", "coverage"),
]


def _csv_defuse(value):
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def _ascii_header(value: str) -> str:
    return "".join(c if (" " <= c <= "~" and c != "%") else quote(c, safe="")
                   for c in value)


def _coverage_of(dump: Dump) -> tuple[str, str, dict]:
    report = dump.validation() or {}
    manifest = dump.manifest() or {}
    label = coverage.coverage_label(report, manifest)
    scope = coverage.scope_note(manifest)
    state = coverage.checks_state(report)
    headers: dict[str, str] = {}
    if state["none_selected"]:
        headers["X-Checks-Not-Run"] = coverage.NONE_SELECTED
    elif state["not_run"]:
        headers["X-Checks-Not-Run"] = ",".join(state["not_run"])
    if scope:
        headers["X-Snapshot-Scope"] = _ascii_header(scope)
    return label, scope, headers


def _scope_headers(dump: Dump) -> dict:
    scope = coverage.scope_note(dump.manifest() or {})
    return {"X-Snapshot-Scope": _ascii_header(scope)} if scope else {}


def _refuse_unfinished(dump: Dump) -> None:
    if dump.in_progress() or str((dump.manifest() or {}).get("status") or "") == "running":
        raise archive.DumpInProgress(
            f"snapshot {dump.dump_id} is still being written")


def _findings_csv(rows: list[dict], coverage_text: str = "complete") -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([header for _key, header in _CSV_COLUMNS])
    if not rows and coverage_text != "complete":
        rows = [{"status": "no-data", "scope": "",
                 "message": ("no checks were run or selected"
                             if coverage_text == coverage.NONE_SELECTED
                             else coverage_text)}]
    for row in rows:
        cells = []
        for key, _heading in _CSV_COLUMNS:
            value = coverage_text if key == "coverage" else row.get(key, "")
            if key == "acknowledged":
                partly = row.get("acknowledged_partly") or []
                value = ("yes" if value else
                         f"partly ({', '.join(partly)})" if partly else "no")
            cells.append(_csv_defuse(value))
        writer.writerow(cells)
    return buf.getvalue()


def _findings_markdown(dump: Dump, rows: list[dict], status_filter: str,
                       report: Optional[dict] = None) -> str:
    manifest = dump.manifest() or {}
    model = dump.model() or {}
    programme = (ModelContext(model).programme_name()
                 or (manifest.get("programme") or {}).get("name") or "—")
    year = _dump_year(dump, model)
    scope = f"{_md(status_filter)} findings only" if status_filter else "all findings"

    grouped: dict[str, list[dict]] = {}
    order: list[str] = []
    for row in rows:
        code = row["code"]
        if code not in grouped:
            grouped[code] = []
            order.append(code)
        grouped[code].append(row)
    order = sorted(c for c in order if c) + ([""] if "" in grouped else [])

    lines = [f"# Actions — {_md(programme)}", ""]
    lines.append(f"Snapshot `{dump.dump_id}`"
                 + (f" · academic year {_md(year)}" if year else "")
                 + f" · {scope}")
    if dump.is_demo():
        lines.append(f"**{archive.DEMO_NOTICE}.**")
    n_courses = len([c for c in order if c])
    lines.append(f"{len(rows)} finding{'s' if len(rows) != 1 else ''} "
                 f"across {n_courses} course{'s' if n_courses != 1 else ''}. "
                 "Ticked boxes are findings already acknowledged as OK.")
    lines.append("")
    report = report if report is not None else (dump.validation() or {})
    warning = coverage.notice(report, manifest)
    if warning:
        lines[0:0] = [f"> {warning}", ""]
    for code in order:
        code_rows = grouped[code]
        if code:
            name = code_rows[0]["course_name"]
            lines.append(f"## {_md(code)}"
                         + (f" — {_md(name)}" if name else ""))
        else:
            lines.append("## Not attributable to a single course")
        lines.append("")
        for row in code_rows:
            box = "x" if row["acknowledged"] else " "
            where = f" — {_md(row['scope_name'])}" if row["scope_name"] else ""
            lines.append(f"- [{box}] **{_md(row['rule_id'])}** "
                         f"({_md(row['status'])}){where}: {_md(row['message'])}")
            if row["evidence"]:
                lines.append(f"  - evidence: {_md(row['evidence'])}")
            if row["acknowledged"]:
                note = row["acknowledgement_note"]
                lines.append("  - acknowledged as OK"
                             + (f": {_md(note)}" if note else ""))
            elif row.get("shared_by"):
                done = row.get("acknowledged_partly") or []
                lines.append(
                    f"  - shared by {_md(', '.join(row['shared_by']))}; "
                    + (f"acknowledged as OK for {_md(', '.join(done))} only"
                       if done else "acknowledged for none of them"))
        lines.append("")
    if not rows:
        state = coverage.checks_state(report)
        if state["none_selected"]:
            lines.append("_No checks are selected — nothing was validated, so there is nothing to list._")
        elif warning:
            lines.append("_No findings among the checks that were run (see the notice above)._")
        else:
            lines.append("_Nothing to chase — no findings match this filter._")
        lines.append("")
    return "\n".join(lines)


def _download_name(stem: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", stem)


