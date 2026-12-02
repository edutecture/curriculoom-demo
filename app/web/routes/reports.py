from __future__ import annotations

from fastapi import Request
from fastapi.responses import FileResponse, HTMLResponse, Response

from app import config
from app.store import archive
from app.ui import jobs
from app.validation import selection as rule_selection
from app.web.application import app
from app.web.backends import course_key, report_spec
from app.web.templating import _bad_request, _not_found, _redirect, _render
from app.web.views.courses import _compare_options
from app.web.views.exports import _course_facts_by_code


def _report_form_ctx() -> dict:
    return {
        "options": _compare_options(),
        "kinds": report_spec.KINDS,
        "rules": report_spec.ALL_RULES & rule_selection.selected_ids(),
        "default_rules": report_spec.default_rules() & rule_selection.selected_ids(),
        "page_sizes": report_spec.PAGE_SIZES,
        "verdicts": report_spec.VERDICTS,
        "formats": jobs.REPORT_FORMATS,
        "reports": [j.snapshot() for j in jobs.report_jobs()],
    }


def _snapshot_b_options(snapshot_a: str = "") -> list[dict]:
    opts = _compare_options()
    if not snapshot_a:
        return opts
    programme = next((o["programme"] for o in opts
                      if o["snapshot_id"] == snapshot_a), None)
    if programme is None:
        return opts
    return [o for o in opts if o["snapshot_id"] != snapshot_a
            and o["programme"] == programme]


def _course_options(snapshot_a: str, snapshot_b: str = "",
                    kind: str = "") -> list[dict]:
    snapshots = [snapshot_a]
    if kind == "diff" and snapshot_b:
        snapshots.append(snapshot_b)
    by_code: dict[str, dict] = {}
    for snap in snapshots:
        dump = archive.get_dump(snap)
        if not dump:
            continue
        try:
            facts = _course_facts_by_code(dump.model() or {})
        except Exception:  # noqa: BLE001 — a broken snapshot offers no courses
            continue
        for code, about in facts.items():
            key = course_key(code) if course_key else code
            by_code.setdefault(key, (code, about))
    return [{"code": code, "name": about["name"]}
            for code, about in sorted(by_code.values(),
                                      key=lambda pair: pair[0].lower())]


@app.get("/reports", response_class=HTMLResponse)
def reports_page(request: Request) -> HTMLResponse:
    """Compose a circulatable report and watch past ones. The report itself is
    a pure projection of the archive, so this page never mutates anything.
    Flash messages (bad spec, full queue) arrive via the `?msg=` query param
    that `_render` injects into every page."""
    if report_spec is None:
        return _not_found(request, "reports — the reports module is unavailable")
    return _render(request, "reports.html", **_report_form_ctx())


@app.get("/reports/snapshot-b-options", response_class=HTMLResponse)
def snapshot_b_options(request: Request, snapshot_a: str = "",
                       snapshot_b: str = "") -> HTMLResponse:
    """htmx fragment: ONLY the Snapshot B `<label id="report-b">` block,
    re-filtered to snapshot A's programme. Fired by the snapshot_a select's
    `hx-trigger="change"`; `snapshot_b` rides along (hx-include) so a change of
    A preserves the reviewer's B choice when it still exists in the filtered
    list.

    Empty/unknown A degrades to the full list; a programme with no other
    snapshot renders one disabled option (see `_snapshot_b_options` and
    `_snapshot_b.html`, which the initial form render also includes — one
    source of truth for labels and order).

    A kind switch back to 'diff' needs no re-fetch: while B was hidden its
    change events still fired (display:none selects still emit `change`), so
    the filtered list already tracks the current A."""
    if report_spec is None:
        return _not_found(request, "reports — the reports module is unavailable")
    return _render(request, "_snapshot_b.html",
                   b_options=_snapshot_b_options(snapshot_a),
                   selected_b=snapshot_b)


@app.get("/reports/course-options", response_class=HTMLResponse)
def course_options(request: Request, snapshot_a: str = "",
                   snapshot_b: str = "", kind: str = "") -> HTMLResponse:
    """htmx fragment: ONLY the course multi-select's `<label id="report-courses">`
    block, re-offering the courses of the current snapshot pair — the union of
    A's and B's courses for a diff, A's alone otherwise (`_course_options`).

    Fired by a change of EITHER snapshot select, and by the kind select too so
    switching to/from diff re-scopes immediately (kind rides along in
    hx-include for exactly that). `course_codes` rides along as well: the
    values the reviewer already ticked arrive as repeated query params and are
    re-selected here when still present — the same trick the B fragment uses
    for its own select."""
    if report_spec is None:
        return _not_found(request, "reports — the reports module is unavailable")
    selected = {c for c in request.query_params.getlist("course_codes") if c}
    return _render(request, "_courses_field.html",
                   course_options=_course_options(snapshot_a, snapshot_b, kind),
                   selected_courses=selected)


@app.post("/reports")
async def make_report(request: Request) -> Response:
    """Build a `ReportSpec` from the form and hand it to a render job. On a bad
    spec or a full queue we bounce back to the form with a message rather than
    500 — every failure here is user-correctable."""
    if report_spec is None:
        return _not_found(request, "reports — the reports module is unavailable")
    form = await request.form()

    def _many(name: str) -> list[str]:
        return [v.strip() for v in form.getlist(name) if v.strip()]

    codes = [c.strip() for c in form.getlist("course_codes") if c.strip()]
    try:
        report_spec.check_course_codes(codes)
    except report_spec.SpecError as e:
        return _bad_request(request, str(e))
    fmt = str(form.get("format", "md")).strip() or "md"
    try:
        spec = report_spec.ReportSpec(
            kind=str(form.get("kind", "checks")).strip(),
            snapshot_a=str(form.get("snapshot_a", "")).strip(),
            snapshot_b=str(form.get("snapshot_b", "")).strip(),
            course_codes=tuple(codes),
            rules=frozenset(_many("rules")),
            include_verdicts=frozenset(_many("include_verdicts")),
            page_size=str(form.get("page_size", report_spec.PAGE_SIZES[0])).strip(),
            hide_acknowledged="hide_acknowledged" in form,
        )
        report_spec.validate_spec(spec)
    except report_spec.SpecError as e:
        return _redirect("/reports", msg=str(e))

    try:
        job = jobs.start_report(spec, fmt=fmt)
    except jobs.ReportCapacityError as e:
        return _redirect("/reports", msg=str(e))
    return _redirect(f"/jobs/{job.id}")


@app.get("/reports/{job_id}/{filename}")
def report_file(request: Request, job_id: str, filename: str) -> Response:
    """Serve one rendered artifact. `job_id`/`filename` are untrusted, so the
    resolved path MUST stay inside that job's own directory — a report is never
    a way to read arbitrary files off the box."""
    try:
        root = (config.REPORTS_DIR / job_id).resolve()
        target = (root / filename).resolve()
        inside = (root.parent == config.REPORTS_DIR.resolve()
                  and target.parent == root and target.is_file())
    except (OSError, ValueError):
        inside = False
    if not inside:
        return _not_found(request, "report file")
    media = "application/pdf" if target.suffix == ".pdf" else "text/plain"
    return FileResponse(target, media_type=media, filename=target.name)

