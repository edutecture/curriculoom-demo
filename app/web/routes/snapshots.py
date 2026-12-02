from __future__ import annotations

import os
import tempfile
import threading
import weakref
from datetime import datetime, timezone
from fastapi import Request
from fastapi.responses import HTMLResponse, PlainTextResponse, Response, StreamingResponse
from typing import Optional

from app import config, coverage
from app.store import archive
from app.ui import jobs
from app.validation.context import ModelContext
from app.validation import selection as rule_selection
from app.web.application import RECORD_SECTIONS, app, templates
from app.web.backends import store_export
from app.web.templating import (
    _audit_events, _latest_dump, _not_found, _programmes_overview, _render,
)
from app.web.views.exports import _refuse_unfinished
from app.web.views.values import _assessment_summary, _build_outline, _render_cell


@app.api_route("/", methods=["GET", "HEAD"], response_class=HTMLResponse)
def dashboard(request: Request) -> HTMLResponse:
    latest = _latest_dump()
    manifest = latest.manifest() if latest else {}
    validation = latest.validation() if latest else {}
    val_rules = [{"id": r.get("id"), "title": r.get("title"),
                  "status": r.get("status")} for r in validation.get("rules", [])]
    return _render(
        request, "index.html",
        latest=latest.dump_id if latest else None,
        manifest=manifest,
        validation=validation,
        scope_note=coverage.scope_note(manifest),
        val_rules=val_rules,
        programmes=_programmes_overview(),
        events=_audit_events(8),
    )

@app.get("/dumps", response_class=HTMLResponse)
def dumps_page(request: Request) -> HTMLResponse:
    rows = []
    for dump in archive.list_dumps():
        m = dump.manifest()
        if not dump.supported():
            rows.append({
                "id": dump.dump_id,
                "when": m.get("finished_at") or m.get("started_at"),
                "programme": (m.get("programme") or {}).get("name") or "—",
                "status": ("unreadable" if dump.model_state() == "unreadable"
                           else "unsupported format"),
                "counts": {}, "errors": 0,
                "who": (m.get("source_user") or {}).get("name") or "—",
                "has_validation": False, "unsupported": True,
                "demo": archive.is_demo_manifest(m),
            })
            continue
        validation = dump.validation() or {}
        rows.append({
            "id": dump.dump_id,
            "when": m.get("finished_at") or m.get("started_at"),
            "programme": (m.get("programme") or {}).get("name") or "—",
            "status": m.get("status") or "?",
            "counts": m.get("counts") or {},
            "errors": len(m.get("errors") or []),
            "who": (m.get("source_user") or {}).get("name") or "—",
            "has_validation": bool(validation),
            "not_run": list(validation.get("rules_not_run") or []),
            "scope": coverage.scope_chip(m),
            "demo": archive.is_demo_manifest(m),
            "unsupported": False,
        })
    by_prog: dict[str, list[dict]] = {}
    order: list[str] = []
    for r in rows:
        prog = r["programme"]
        if prog not in by_prog:
            by_prog[prog] = []
            order.append(prog)
        by_prog[prog].append(r)
    groups = [{"programme": p, "rows": by_prog[p]} for p in sorted(order)]
    return _render(request, "dumps.html", rows=rows, groups=groups,
                   n_programmes=len(order))


_ZIP_SPOOL_MAX_BYTES = 16 * 1024 * 1024
_ZIP_STREAM_CHUNK = 64 * 1024


_export_lock = threading.Lock()
_exports_running = 0


def _acquire_export_slot() -> bool:
    global _exports_running
    with _export_lock:
        if _exports_running >= max(1, config.MAX_CONCURRENT_EXPORTS):
            return False
        _exports_running += 1
        return True


def _export_slot_releaser():
    done = threading.Event()

    def release() -> None:
        global _exports_running
        with _export_lock:
            if done.is_set():
                return
            done.set()
            _exports_running -= 1
    return release


def _spool_dir() -> Optional[str]:
    data = config.DATA_DIR
    try:
        return str(data) if data.is_dir() and os.access(data, os.W_OK) else None
    except OSError:
        return None


def _zip_stream_response(fill, filename: str, on_done=None) -> Response:
    tmp = tempfile.SpooledTemporaryFile(max_size=_ZIP_SPOOL_MAX_BYTES,
                                        dir=_spool_dir())
    try:
        fill(tmp)
        size = tmp.tell()
        tmp.seek(0)
    except BaseException:
        tmp.close()
        if on_done:
            on_done()
        raise

    def _chunks():
        try:
            while True:
                chunk = tmp.read(_ZIP_STREAM_CHUNK)
                if not chunk:
                    break
                yield chunk
        finally:
            tmp.close()
            if on_done:
                on_done()

    body = _chunks()
    if on_done:
        weakref.finalize(body, on_done)
    return StreamingResponse(
        body, media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"',
                 "Content-Length": str(size)})


@app.get("/dumps/export.zip")
def dumps_export_all() -> Response:
    """Download the WHOLE archive as one zip — every snapshot's model.json and
    manifest, its validation.json when checks have been run on it, and its raw
    source responses when the source stored any, each under its own
    `<dump_id>/` folder. Built
    with stdlib zipfile and streamed from a spooled temp file (bounded memory);
    contains exactly what the archive contains."""
    if not store_export:
        return PlainTextResponse("Export module unavailable.", status_code=503)
    if not _acquire_export_slot():
        return PlainTextResponse(
            "Another whole-archive export is already running. It builds an "
            "archive-sized file, so only "
            f"{max(1, config.MAX_CONCURRENT_EXPORTS)} may run at a time - try "
            "again in a minute, or export single snapshots meanwhile.",
            status_code=429, headers={"Retry-After": "30"})
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return _zip_stream_response(store_export.write_archive_zip,
                                f"curriculoom-archive-{stamp}.zip",
                                on_done=_export_slot_releaser())


@app.get("/dumps/{dump_id}/export.zip")
def dump_export(request: Request, dump_id: str):
    """Download one snapshot as a zip (model.json and manifest, plus
    validation.json when checks have been run on it and raw source responses
    when the source stored any), under a `<dump_id>/` folder."""
    dump = archive.get_dump(dump_id)
    if not dump:
        return _not_found(request, f"dump {dump_id}")
    if not store_export:
        return PlainTextResponse("Export module unavailable.", status_code=503)
    _refuse_unfinished(dump)
    return _zip_stream_response(lambda f: store_export.write_dump_zip(dump, f),
                                f"{dump.dump_id}.zip")


@app.get("/jobs/{job_id}", response_class=HTMLResponse)
def job_page(request: Request, job_id: str) -> HTMLResponse:
    job = jobs.get(job_id)
    if not job:
        return _not_found(request, f"job {job_id}")
    snap = job.snapshot()
    if request.headers.get("hx-request"):
        return templates.TemplateResponse(request, "_job_pane.html", {"job": snap})
    return _render(request, "job.html", job=snap)


@app.get("/dumps/{dump_id}", response_class=HTMLResponse)
def dump_detail(request: Request, dump_id: str) -> HTMLResponse:
    dump = archive.get_dump(dump_id)
    if not dump:
        return _not_found(request, f"dump {dump_id}")
    model = dump.model()
    ctx = ModelContext(model)
    return _render(
        request, "dump_detail.html",
        dump_id=dump.dump_id,
        manifest=dump.manifest(),
        model_counts=ctx.counts(),
        curricula=ctx.curricula(),
        outline=_build_outline(model) if model else [],
        has_model=bool(model),
        has_validation=bool(dump.validation()),
        no_checks=not rule_selection.selected_ids(),
        rules_not_run=list((dump.validation() or {}).get("rules_not_run") or []),
    )


@app.get("/dumps/{dump_id}/{section}/{record_id}", response_class=HTMLResponse)
def record_page(request: Request, dump_id: str, section: str, record_id: str) -> HTMLResponse:
    """One record's page: `/courses/<id>`, `/assessments/<id>`, or
    `/outline/<id>` for any other kind. A course under `/assessments/` is not
    found: the address names the kind."""
    if section not in ("courses", "assessments", "outline"):
        return _not_found(request, f"{section} in dump {dump_id}")
    dump = archive.get_dump(dump_id)
    if not dump:
        return _not_found(request, f"dump {dump_id}")
    model = dump.model()
    ctx = ModelContext(model)
    record = ctx.record(record_id)
    kind = ctx.kind_of(record) if record else ""
    if not record or RECORD_SECTIONS.get(kind, "outline") != section:
        return _not_found(request, f"{section} {record_id} in dump {dump_id}")
    rows = [_render_cell(ctx, record, field_key, cell)
            for field_key, cell in (record.get("fields") or {}).items()]
    course = ctx.course_of(record) if kind == "assessment" else None
    return _render(
        request, "record.html",
        dump_id=dump.dump_id, demo=dump.is_demo(),
        record=record,
        kind=kind,
        rows=rows,
        parent_course=course,
        assessments=_assessment_summary(ctx, record)
                    if kind == "course" else [],
        missing=ctx.required_missing(record),
    )

