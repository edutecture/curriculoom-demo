from __future__ import annotations

import csv
import io
from fastapi import Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse

from app import coverage
from app.store import archive
from app.validation.engine import STATUSES, refusal as _validation_refusal, run_validation
from app.web.application import app, templates
from app.web.backends import _copy_all, assessments_per_ilo, ilo_course_coverage
from app.web.templating import _bad_request, _not_found, _rebuild_index, _redirect, _render
from app.web.views.exports import (
    _coverage_of, _csv_defuse, _download_name, _finding_rows, _findings_csv,
    _findings_markdown, _refuse_unfinished, _scope_headers,
)
from app.web.views.findings import _NOTHING_TO_ACKNOWLEDGE, _report_vm


@app.get("/dumps/{dump_id}/validation", response_class=HTMLResponse)
def validation_page(request: Request, dump_id: str, status: str = "") -> HTMLResponse:
    dump = archive.get_dump(dump_id)
    if not dump:
        return _not_found(request, f"dump {dump_id}")
    report = _report_vm(dump, status_filter=status)
    if report is not None and _copy_all is not None:
        shown = [f for rule in report["rules"] for f in rule["findings"]]
        prog = ((report.get("programme") or {}).get("name") or "").strip()
        label = f"{prog} — {dump.dump_id}" if prog else dump.dump_id
        covered = coverage.coverage_label(report, dump.manifest())
        if status:
            shown = [f for f in shown
                     if (f.get("status") or "") not in _NOTHING_TO_ACKNOWLEDGE]
            only = f"only findings with the verdict {status} are listed"
            covered = (only if covered in ("", "complete")
                       else f"{only}; {covered}")
        report["copy_all"] = _copy_all(shown, label, covered) if shown else ""
    back_url = f"/dumps/{dump.dump_id}/validation" + (f"?status={status}" if status else "")
    ctx = {"dump_id": dump.dump_id, "report": report, "status_filter": status,
           "manifest": dump.manifest(), "back_url": back_url,
           "scope_note": coverage.scope_note(dump.manifest())}
    if request.headers.get("hx-request"):
        return templates.TemplateResponse(request, "_report.html", {"request": request, **ctx})
    return _render(request, "validation.html", **ctx)


@app.get("/dumps/{dump_id}/findings.csv")
def findings_csv(request: Request, dump_id: str, status: str = ""):
    """Every finding as one CSV row — the format a reviewer can filter, sort and
    forward. Same rows, same order and the same `?status=` filter as the HTML
    report, because both are projections of `_report_vm`."""
    dump = archive.get_dump(dump_id)
    if not dump:
        return _not_found(request, f"dump {dump_id}")
    rows = _finding_rows(dump, status_filter=status)
    if rows is None:
        return PlainTextResponse(
            f"Dump {dump_id} has no validation report yet — run validation first.",
            status_code=404)
    name = _download_name(f"findings-{dump_id}" + (f"-{status}" if status else "") + ".csv")
    label, _scope, extra = _coverage_of(dump)
    return PlainTextResponse(
        _findings_csv(rows, label), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"', **extra})


@app.get("/dumps/{dump_id}/assessments-per-ilo.csv")
def assessments_per_ilo_csv(request: Request, dump_id: str):
    """Assessments per programme ILO, split by assessment purpose — the
    counts grid a programme committee reads next to the coverage matrix."""
    dump = archive.get_dump(dump_id)
    if not dump:
        return _not_found(request, f"dump {dump_id}")
    _refuse_unfinished(dump)
    model = dump.model() or {}
    matrix = assessments_per_ilo(model)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["assessment purpose"]
                    + [_csv_defuse(c["header"]) for c in matrix["columns"]])
    for row in matrix["rows"]:
        writer.writerow([row["purpose"]] + list(row["counts"]))
    name = _download_name(f"assessments-per-ilo-{dump_id}.csv")
    return PlainTextResponse(
        buf.getvalue(), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"',
                 **_scope_headers(dump)})


@app.get("/dumps/{dump_id}/ilo-coverage.csv")
def ilo_coverage_csv(request: Request, dump_id: str):
    """Course x programme-ILO breadth matrix: TRUE where the course reaches
    the ILO through at least one of its goals, FALSE where it does not."""
    dump = archive.get_dump(dump_id)
    if not dump:
        return _not_found(request, f"dump {dump_id}")
    _refuse_unfinished(dump)
    model = dump.model() or {}
    matrix = ilo_course_coverage(model)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["code", "name"]
                    + [_csv_defuse(c["header"]) for c in matrix["columns"]])
    for row in matrix["rows"]:
        writer.writerow([_csv_defuse(row["code"]), _csv_defuse(row["name"])]
                        + row["cells"])
    name = _download_name(f"ilo-coverage-{dump_id}.csv")
    return PlainTextResponse(
        buf.getvalue(), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"',
                 **_scope_headers(dump)})


@app.get("/dumps/{dump_id}/actions.md")
def findings_actions_md(request: Request, dump_id: str, status: str = "fail"):
    """The same findings as a course-by-course checklist to paste into an email.
    Defaults to `status=fail` — the list you actually chase; pass an empty
    `?status=` for everything."""
    if status and status not in STATUSES:
        return _bad_request(request, f"Unknown status {status[:40]!r}; use one of "
                                     f"{', '.join(STATUSES)} or leave it empty.")
    dump = archive.get_dump(dump_id)
    if not dump:
        return _not_found(request, f"dump {dump_id}")
    rows = _finding_rows(dump, status_filter=status)
    if rows is None:
        return PlainTextResponse(
            f"# No validation report\n\nDump `{dump_id}` has not been validated yet.\n",
            status_code=404, media_type="text/markdown; charset=utf-8")
    name = _download_name(f"actions-{dump_id}" + (f"-{status}" if status else "") + ".md")
    _label, _scope, extra = _coverage_of(dump)
    return PlainTextResponse(
        _findings_markdown(dump, rows, status),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"', **extra})


@app.post("/dumps/{dump_id}/validate")
def run_validate(dump_id: str) -> RedirectResponse:
    dump = archive.get_dump(dump_id)
    if not dump:
        return _redirect("/dumps", msg="No such snapshot.")
    why = _validation_refusal(dump)
    if why:
        return _redirect(f"/dumps/{dump_id}", msg=why)
    try:
        report = run_validation(dump)
    except (RuntimeError, archive.UnsupportedVocabulary, archive.DumpInProgress) as e:
        return _redirect(f"/dumps/{dump_id}", msg=str(e))
    dump.write_validation(report)
    _rebuild_index()
    return _redirect(f"/dumps/{dump_id}/validation")

