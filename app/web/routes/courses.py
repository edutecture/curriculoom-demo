from __future__ import annotations

import re
from fastapi import Form, Query, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse
from urllib.parse import quote

from app import auth, config, coverage
from app.store import archive
from app.validation import selection as rule_selection
from app.validation.context import ModelContext
from app.years import sort_academic_years
from app.web.application import app
from app.web.backends import (
    cilo_ilo_matrix, course_diff, courses_view, default_diff_pair, find_course, ordered_pair,
    overrides_store, snapshot_pair_diff, snapshots_with_course, to_markdown,
)
from app.web.templating import (
    _bad_request, _not_found, _redirect, _render, _safe_local_path, _truthy,
)
from app.web.views.courses import (
    _assessment_col_links, _compare_options, _course_copy_all, _course_field_rows,
    _course_findings_by_rule, _courses_index, _scope_notes,
)
from app.web.views.findings import (
    _ACK_NOTE_MAX, _AUDIT_MESSAGE_MAX, _NOTHING_TO_ACKNOWLEDGE, _ack_change_allowed,
    _acknowledgeable, _course_history, _dump_year, _exclusion_lookup, _prev_year_label,
    _prev_year_verdicts,
)
from app.web.views.values import _assessment_summary


def _has_open(row: dict) -> bool:
    return bool(row.get("open_fail") or row.get("open_warn"))


def _row_not_run_notes(rows: list[dict]) -> list[dict]:
    out, seen = [], set()
    for r in rows:
        sid = r.get("snapshot_id")
        if not sid or sid in seen:
            continue
        seen.add(sid)
        dump = archive.get_dump(sid)
        not_run = list((dump.validation() or {}).get("rules_not_run") or []) if dump else []
        if not_run:
            out.append({"snapshot_id": sid, "not_run": not_run})
    return out


def _row_scope_notes(rows: list[dict]) -> list[dict]:
    out, seen = [], set()
    for r in rows:
        sid = r.get("snapshot_id")
        if not sid or sid in seen:
            continue
        seen.add(sid)
        dump = archive.get_dump(sid)
        note = coverage.scope_note(dump.manifest()) if dump else ""
        if note:
            out.append({"snapshot_id": sid, "note": note})
    return out


@app.get("/courses", response_class=HTMLResponse)
def courses_page(request: Request, ay: str = "",
                 open_only: str = Query("", alias="open")) -> HTMLResponse:
    """The triage queue: every course ranked by how much is still OPEN on it.

    `?open=1` hides the courses we KNOW are clean — validated, with no open fail
    and no open warning. A course that has no snapshot that year, or a snapshot
    that was never validated, is unknown rather than clean, so it stays listed."""
    rows, years = _courses_index(ay)
    selected_ay = ay if ay in years else ""
    totals = {
        "courses": len(rows),
        "with_open": sum(1 for r in rows if _has_open(r)),
        "open_fail": sum(r.get("open_fail", 0) for r in rows),
        "open_warn": sum(r.get("open_warn", 0) for r in rows),
        "ack_fail": sum(r.get("ack_fail", 0) for r in rows),
        "ack_warn": sum(r.get("ack_warn", 0) for r in rows),
        "validated": sum(1 for r in rows if r.get("has_validation")),
    }
    export_dump_id = max((r["snapshot_id"] for r in rows
                          if r.get("has_validation") and r.get("snapshot_id")),
                         default="")
    only_open = _truthy(open_only)
    if only_open:
        rows = [r for r in rows if _has_open(r) or not r.get("has_validation")]
    by_prog: dict[str, list[dict]] = {}
    order: list[str] = []
    for r in rows:
        prog = r["programme"]
        if prog not in by_prog:
            by_prog[prog] = []
            order.append(prog)
        by_prog[prog].append(r)
    groups = [{"programme": p, "courses": by_prog[p]} for p in sorted(order)]
    return _render(request, "courses.html", groups=groups, total=len(rows),
                   available=bool(courses_view), years=years, selected_ay=selected_ay,
                   totals=totals, only_open=only_open,
                   export_dump_id=export_dump_id,
                   scope_notes=_row_scope_notes(rows),
                   not_run_notes=_row_not_run_notes(rows))


@app.get("/courses/{code}", response_class=HTMLResponse)
def course_page(request: Request, code: str, ay: str = "") -> HTMLResponse:
    if not (courses_view and cilo_ilo_matrix and find_course and snapshots_with_course):
        return _not_found(request, f"course {code} — course views are unavailable")
    history = _course_history(code)
    if not history:
        return _not_found(request, f"course {code}")
    years_available = sort_academic_years(h.get("year") for h in history)
    chosen = next((h for h in history if h.get("year") == ay), None) if ay else None
    if chosen is None and years_available:
        chosen = next((h for h in history if h.get("year") == years_available[0]),
                      None)
    chosen = chosen or history[0]
    snap = chosen["snapshot_id"]
    dump = archive.get_dump(snap)
    if not dump:
        return _not_found(request, f"course {code}")
    model = dump.model()
    course = find_course(model, code)
    if not course:
        return _not_found(request, f"course {code}")
    ctx = ModelContext(model)
    report = dump.validation() or {}
    has_val = bool(report.get("rules"))
    findings: list[dict] = []
    by_status: dict = {}
    worst_status = None
    try:
        cv = courses_view(model, report)
        for c in cv.get("courses", []):
            if c.get("course_id") == course["id"]:
                findings = c.get("findings", [])
                by_status = c.get("by_status", {})
                worst_status = c.get("worst")
                break
    except Exception:  # noqa: BLE001 — degrade to no-findings, never 500
        pass
    record_kinds = {r["id"]: ctx.kind_of(r) for r in ctx.records()}
    try:
        matrix = cilo_ilo_matrix(model, course)
    except Exception:  # noqa: BLE001
        matrix = None
    academic_year = _dump_year(dump, model)
    state = _exclusion_lookup(academic_year)
    try:
        prev_verdicts = _prev_year_verdicts(
            code, academic_year,
            programme=ctx.programme_name())
    except Exception:  # noqa: BLE001 — a course page must never 500 on extras
        prev_verdicts = None
    prev_year = _prev_year_label(academic_year)
    stored_code = str(ctx.value(course, "course_code") or code).strip()
    rule_groups = _course_findings_by_rule(findings, record_kinds,
                                           course_code=stored_code, state=state,
                                           all_rules=report.get("rules") or None,
                                           prev_verdicts=prev_verdicts)
    acknowledged = sum(1 for g in rule_groups
                       for f in g["findings"] if f.get("excluded"))
    tnode = ctx.outline_row(course["id"])
    back_url = (f"/courses/{quote(code, safe='')}"
                + (f"?ay={quote(academic_year)}" if ay else ""))
    return _render(
        request, "course_detail.html",
        code=code, dump_id=snap, course=course, demo=dump.is_demo(),
        programme=ctx.programme_name() or "—",
        year=academic_year,
        years_available=years_available, selected_ay=academic_year if ay else "",
        course_semester=tnode.get("semester"), course_block=tnode.get("block"),
        worst=worst_status, by_status=by_status, has_validation=has_val,
        rules_not_run=report.get("rules_not_run") or [],
        rule_groups=rule_groups, acknowledged=acknowledged,
        prev_year=prev_year, has_prev_year=prev_verdicts is not None,
        n_findings=len(findings),
        copy_all_text=_course_copy_all(findings, code, course, academic_year,
                                       coverage.coverage_label(report, dump.manifest())),
        field_rows=_course_field_rows(ctx, course),
        assessments=_assessment_summary(ctx, course),
        assessment_cols=_assessment_col_links(),
        matrix=matrix,
        history=history,
        compare_pairs={h["snapshot_id"]: ordered_pair(h, chosen)
                       for h in history
                       if ordered_pair and h["snapshot_id"] != snap},
        back_url=back_url,
    )


@app.post("/dumps/{dump_id}/overrides")
def set_exclusion(request: Request,
                  dump_id: str,
                  rule_id: str = Form(""),
                  course_code: str = Form(""),
                  finding_key: str = Form(""),
                  active: str = Form("1"),
                  note: str = Form(""),
                  save_note: str = Form(""),
                  next: str = Form("")) -> RedirectResponse:
    """Record (or clear) a manual "OK despite fail/warning" acknowledgement for a
    single finding. Keyed by the snapshot's academic year + the STABLE course code
    + rule + finding, in a separate authoritative DB (snapshots are immutable), so
    the acknowledgement persists across every later snapshot of that year.

    `note` is the reviewer's reason, optional: it is saved with the
    acknowledgement and printed wherever the acknowledgement is. Ticking the
    box with an empty note keeps a note that is already there; `save_note`
    (the button next to an acknowledged finding) changes the note alone, to
    nothing if it is empty, and leaves the acknowledgement in force.

    Gated by the same identity + same-origin middleware as every other POST, and
    ATTRIBUTED to that identity: `actor` is whoever clicked, while the snapshot's
    `source_user` is the attribution the snapshot itself carries. The two
    need not be the same person."""
    back = next if _safe_local_path(next) else f"/dumps/{dump_id}/validation"
    dump = archive.get_dump(dump_id)
    if not dump:
        return _redirect("/dumps", msg="No such snapshot.")
    if not (overrides_store and rule_id and course_code):
        return _redirect(back, msg="Could not record acknowledgement (missing key).")
    for label, value, cap in (("rule", rule_id, 40), ("course code", course_code, 80),
                              ("finding key", finding_key, 200),
                              ("note", note, _ACK_NOTE_MAX)):
        if len(value) > cap:
            return _bad_request(request, f"The {label} is too long (at most {cap} characters).")
    note = " ".join(note.split())
    if not note.isprintable():
        return _bad_request(request, "The note holds characters that cannot be "
                                     "printed; nothing was recorded.")
    if not (rule_id in rule_selection.selected_ids()
            and rule_id in rule_selection.available_ids()):
        return _bad_request(request, f"Unknown or inactive check {rule_id[:40]!r}; "
                                     "nothing was recorded.")
    note_only = _truthy(save_note)
    activate = True if note_only else _truthy(active)
    finding = _acknowledgeable(dump).get((course_code, rule_id, finding_key))
    if finding is None:
        return _bad_request(request, "This snapshot has no such finding, so there "
                                     "is nothing to acknowledge; nothing was recorded.")
    if activate and not note_only and finding["status"] in _NOTHING_TO_ACKNOWLEDGE:
        return _bad_request(request, "This check found nothing to act on here "
                                     "(its verdict is pass or not applicable), so "
                                     "there is nothing to acknowledge; nothing was "
                                     "recorded.")
    academic_year = _dump_year(dump, dump.model() or {})
    if not academic_year:
        return _redirect(back, msg="Could not resolve the snapshot's academic year.")
    if note_only and not overrides_store.is_excluded(
            academic_year, course_code, rule_id, finding_key):
        return _bad_request(request, "This finding is not acknowledged, so there "
                                     "is no acknowledgement to put a note on; "
                                     "nothing was recorded.")
    if not _ack_change_allowed():
        return _render(
            request, "error.html", what="", heading="Too many changes",
            message=("Acknowledgements were changed "
                     f"{config.MAX_ACK_CHANGES_PER_HOUR} times in the last hour, "
                     "which is the limit (CURRICULOOM_MAX_ACK_CHANGES_PER_HOUR); "
                     "nothing was recorded. Try again later."),
            status_code=429)
    identity = auth.identity_of(request)
    try:
        overrides_store.set_override(
            academic_year, course_code, rule_id, finding_key, active=activate,
            note=note if (activate or note_only) else None,
            source_user=(dump.manifest() or {}).get("source_user"),
            actor=identity.subject, actor_method=identity.method)
        archive.audit("override_set", {
            "academic_year": academic_year, "course_code": course_code,
            "rule_id": rule_id, "finding_key": finding_key, "active": activate,
            "dump_id": dump.dump_id, "status": finding["status"],
            "message": finding["message"][:_AUDIT_MESSAGE_MAX],
            **({"note": note} if ((activate and note) or note_only) else {}),
            "actor": identity.subject, "actor_method": identity.method})
    except overrides_store.OverrideCapacityError as e:
        return _render(request, "error.html", what="", message=str(e),
                       heading="Acknowledgement store full", status_code=409)
    except Exception as e:  # noqa: BLE001
        return _redirect(back, msg=f"Could not record acknowledgement: {e}")
    verb = ("note saved" if note_only
            else "marked OK" if activate else "reset to automatic")
    return _redirect(back, msg=f"{rule_id} · {course_code} {verb} for {academic_year}.")


@app.get("/courses/{code}/diff", response_class=HTMLResponse)
def course_diff_page(request: Request, code: str, a: str = "", b: str = "",
                     show_all: str = Query("", alias="all")) -> HTMLResponse:
    if not (course_diff and snapshots_with_course):
        return _not_found(request, f"course {code} — diff is unavailable")
    snaps = snapshots_with_course(code)
    if not snaps:
        return _not_found(request, f"course {code}")
    ids = [s["snapshot_id"] for s in snaps]
    default_a, default_b = default_diff_pair(snaps)
    a = a or default_a
    b = b or default_b
    show_all = _truthy(show_all)
    diff = None
    markdown = ""
    error = ""
    for sid in (a, b):
        if sid not in ids and archive.get_dump(sid):
            other = archive.get_dump(sid)
            snaps = snaps + [{"snapshot_id": sid, "absent": True,
                              "when": (other.manifest() or {}).get("started_at") or "",
                              "year": _dump_year(other, other.model() or {})}]
    known = {s["snapshot_id"] for s in snaps}
    if a not in known or b not in known:
        error = "Pick two snapshots; at least one of them must contain this course."
    elif a not in ids and b not in ids:
        error = "Neither of these snapshots contains this course."
    else:
        try:
            diff = course_diff(code, a, b)
            markdown = to_markdown(diff, all_fields=show_all) if to_markdown else ""
        except Exception as e:  # noqa: BLE001 — a bad side is a friendly message
            error = str(e)
    return _render(request, "course_diff.html", code=code, snaps=snaps,
                   a=a, b=b, show_all=show_all, diff=diff, error=error,
                   markdown=markdown,
                   scope_notes=_scope_notes(a, b) if diff else [])


@app.get("/courses/{code}/diff.md")
def course_diff_md(code: str, a: str = "", b: str = "",
                   show_all: str = Query("", alias="all")) -> PlainTextResponse:
    if not (course_diff and to_markdown):
        return PlainTextResponse("Diff module unavailable.", status_code=503)
    if not (a and b) and snapshots_with_course:
        default_a, default_b = default_diff_pair(snapshots_with_course(code))
        a, b = a or default_a, b or default_b
    try:
        diff = course_diff(code, a, b)
    except Exception as e:  # noqa: BLE001
        return PlainTextResponse(f"# Diff error\n\n{e}\n", status_code=400,
                                 media_type="text/markdown; charset=utf-8")
    text = to_markdown(diff, all_fields=_truthy(show_all))
    fname = re.sub(r"[^A-Za-z0-9._-]+", "_", f"diff-{code}-{a}-vs-{b}.md")
    return PlainTextResponse(
        text, media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'})


@app.get("/compare", response_class=HTMLResponse)
def compare_snapshots(request: Request, a: str = "", b: str = "") -> HTMLResponse:
    """Pairwise compare of ANY two snapshots (typically two academic years of one
    programme): a course-by-course change summary linking to the detailed per-
    course diffs. Reachable from the snapshots list. Any two snapshots can be
    compared at any time — the archive is permanent, so nothing here is ever
    unavailable because a snapshot was pruned (there is no prune)."""
    if not snapshot_pair_diff:
        return _not_found(request, "compare — the diff module is unavailable")
    options = _compare_options()
    pair = None
    error = ""
    if a and b:
        try:
            pair = snapshot_pair_diff(a, b)
        except Exception as e:  # noqa: BLE001 — a bad id is a friendly message
            error = str(e)
    return _render(request, "compare.html", options=options, a=a, b=b,
                   pair=pair, error=error,
                   scope_notes=_scope_notes(a, b) if pair else [])

