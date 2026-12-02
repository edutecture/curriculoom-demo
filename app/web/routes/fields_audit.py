from __future__ import annotations

import re
from fastapi import Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from urllib.parse import urlsplit

from app import __version__, extensions
from app.sources import ingest as snapshot_ingest, registry as sources_registry
from app.sources.base import SnapshotRequest, SourceStatus
from app.store import archive
from app.ui import jobs
from app.validation.context import ModelContext
from app.web.application import app
from app.web.backends import field_display_name, resolve_value, value_pair, word_diff, word_tokens
from app.web.templating import (
    _audit_events, _latest_dump, _rebuild_index, _redirect, _render, _safe_local_path,
)
from app.years import sort_academic_years
from app.web.views.findings import _dump_year


_KIND_ORDER = {"programme": 0, "course": 1, "assessment": 2}


FIELD_VIEW_MAX_WORDS = 90

_AY_UNKNOWN = "?"


def _ay_key(value: str) -> str:
    return "" if value == _AY_UNKNOWN else value


def _ay_param(key: str) -> str:
    return _AY_UNKNOWN if key == "" else key


def _ay_label(key: str) -> str:
    return key or "unknown year"


def _clamp_words(text: str, limit: int = FIELD_VIEW_MAX_WORDS) -> tuple[str, bool]:
    if not text or not word_tokens:
        return text, False
    toks = word_tokens(text)
    if len(toks) <= limit:
        return text, False
    return "".join(toks[:limit]).rstrip(), True


def _field_view_courses(dumps: list) -> tuple[dict, dict]:
    records: dict[str, tuple] = {}
    meta: dict[str, dict] = {}
    for dump, model in dumps:
        try:
            ctx = ModelContext(model)
            programme = ctx.programme_name() or "—"
            for cid in ctx.course_ids():
                record = ctx.record(cid)
                if not record:
                    continue
                code = ((record.get("fields") or {}).get("course_code") or {}).get("value")
                code = str(code).strip() if isinstance(code, str) else ""
                if not code or code in records:
                    continue
                records[code] = (ctx, record)
                meta[code] = {"code": code, "name": record.get("name") or code,
                              "programme": programme,
                              "snapshot_id": dump.dump_id}
        except Exception:  # noqa: BLE001 — one broken snapshot never breaks the page
            continue
    return records, meta


def _field_label(ctx: ModelContext, record: dict, field_key: str) -> str:
    if field_display_name is None:  # pragma: no cover — import fallback
        cell = ctx.cell(record, field_key)
        return str(cell.get("name") or field_key)
    return field_display_name(ctx, record, field_key)


def _field_choices(records: dict) -> list[dict]:
    labels: dict[str, str] = {}
    for ctx, record in records.values():
        for field_key, cell in (record.get("fields") or {}).items():
            if cell.get("type") == "section":
                continue
            if field_key not in labels:
                labels[field_key] = _field_label(ctx, record, field_key)
    return sorted(({"field_key": c, "label": lbl} for c, lbl in labels.items()),
                  key=lambda f: (f["label"].lower(), f["field_key"]))


def _field_tokens(av: str, bv: str) -> dict:
    if av == bv or not word_diff:
        return {"a_tokens": [{"text": av, "op": "same"}] if av else [],
                "b_tokens": [{"text": bv, "op": "same"}] if bv else [],
                "diff_truncated": False}
    wd = word_diff(av, bv, max_words=FIELD_VIEW_MAX_WORDS)
    return {"a_tokens": wd["old"], "b_tokens": wd["new"],
            "diff_truncated": wd["truncated"]}


def _field_view(ay: str, field: str, vs: str) -> dict:
    by_year: dict[str, list] = {}
    for dump in archive.list_dumps():
        if not dump.supported():
            continue
        model = dump.model()
        if not model:
            continue
        by_year.setdefault(_dump_year(dump, model) or "", []).append((dump, model))
    years = sort_academic_years(by_year)
    if "" in by_year:
        years = years + [""]
    if not years:
        return {"years": [], "rows": [], "fields": [], "selected_ay": "",
                "selected_field": "", "field_label": "", "vs": "",
                "compare": False, "a": {}, "b": {}, "clamped_any": False}
    key = _ay_key(ay) if _ay_key(ay) in by_year and (ay or ay == _AY_UNKNOWN) else years[0]
    vs_key = _ay_key(vs) if vs and _ay_key(vs) in by_year and _ay_key(vs) != key else None

    records, meta = _field_view_courses(by_year[key])
    fields = _field_choices(records)
    known = {f["field_key"] for f in fields}
    selected = field if field in known else (fields[0]["field_key"] if fields else "")
    label = next((f["label"] for f in fields if f["field_key"] == selected), "")

    other_records, other_meta = ({}, {})
    if vs_key is not None:
        other_records, other_meta = _field_view_courses(by_year[vs_key])
        ranked = sort_academic_years([key, vs_key])
        newer = ranked[0] if ranked else key
        older_key = vs_key if newer == key else key
        newer_key = key if newer == key else vs_key
    else:
        older_key = newer_key = key

    sides = {key: (records, meta), vs_key: (other_records, other_meta)}
    codes = sorted(set(meta) | set(other_meta), key=str.lower)
    rows: list[dict] = []
    clamped_any = False
    for code in codes:
        a_records, a_meta = sides[older_key]
        b_records, b_meta = sides[newer_key]
        info = b_meta.get(code) or a_meta.get(code) or {"code": code, "name": code,
                                                        "programme": "—"}
        try:
            ca, ia = a_records.get(code, (None, None))
            cb, ib = b_records.get(code, (None, None))
            if vs_key is None:
                av = ""
                bv = resolve_value(cb, ib, selected) if (cb and ib and selected) else ""
            elif selected and value_pair:
                av, bv = value_pair(ca, ia, cb, ib, selected)
            else:
                av = bv = ""
        except Exception:  # noqa: BLE001 — a missing/odd cell reads as blank
            av = bv = ""
        av, ca_clamp = _clamp_words(av)
        bv, cb_clamp = _clamp_words(bv)
        clamped_any = clamped_any or ca_clamp or cb_clamp
        row = {**info, "a_value": av, "b_value": bv,
               "a_clamped": ca_clamp, "b_clamped": cb_clamp,
               "a_present": code in a_meta, "b_present": code in b_meta,
               "changed": bool(vs_key is not None and av != bv)}
        row.update(_field_tokens(av, bv) if vs_key is not None
                   else {"a_tokens": [], "b_tokens": [], "diff_truncated": False})
        rows.append(row)

    return {
        "years": [{"key": y, "param": _ay_param(y), "label": _ay_label(y)}
                  for y in years],
        "selected_ay": _ay_param(key),
        "selected_ay_label": _ay_label(key),
        "vs": _ay_param(vs_key) if vs_key is not None else "",
        "compare": vs_key is not None,
        "a": {"key": older_key, "label": _ay_label(older_key)},
        "b": {"key": newer_key, "label": _ay_label(newer_key)},
        "fields": fields,
        "selected_field": selected,
        "field_label": label,
        "rows": rows,
        "changed_count": sum(1 for r in rows if r["changed"]),
        "clamped_any": clamped_any,
        "max_words": FIELD_VIEW_MAX_WORDS,
    }


@app.get("/fields/values", response_class=HTMLResponse)
def field_values_page(request: Request, field: str = "", ay: str = "",
                      vs: str = "") -> HTMLResponse:
    """One field, every course — the transpose of the course page, optionally
    compared against another academic year."""
    try:
        view = _field_view(ay, field, vs)
    except Exception:  # noqa: BLE001 — the page degrades, it never 500s
        view = {"years": [], "rows": [], "fields": [], "selected_ay": "",
                "selected_field": "", "field_label": "", "vs": "",
                "compare": False, "a": {}, "b": {}, "clamped_any": False}
    return _render(request, "field_values.html", **view)


@app.get("/fields", response_class=HTMLResponse)
def fields_page(request: Request) -> HTMLResponse:
    latest = _latest_dump()
    model = latest.model() if latest else {}
    ctx = ModelContext(model)
    defs = ctx.field_catalogue()
    used_by: dict[str, str] = {}
    for it in ctx.records():
        for cell in (it.get("fields") or {}).values():
            did = ctx.cell_field_id(cell)
            if did and did not in used_by:
                used_by[did] = ctx.kind_of(it) or "other"
    groups: dict[str, list[dict]] = {}
    for did, d in defs.items():
        kind = used_by.get(did, "other")
        groups.setdefault(kind, []).append({**d, "id": did})
    for kind in groups:
        groups[kind].sort(key=lambda d: int(d["id"]) if str(d["id"]).isdigit() else 0)
    ordered = sorted(groups.items(),
                     key=lambda kv: (_KIND_ORDER.get(kv[0], 9), kv[0]))
    return _render(request, "fields.html",
                   dump_id=latest.dump_id if latest else None,
                   groups=ordered,
                   notes=extensions.field_notes(defs),
                   total=len(defs))


@app.get("/audit", response_class=HTMLResponse)
def audit_page(request: Request) -> HTMLResponse:
    return _render(request, "audit.html", events=_audit_events(200))


@app.post("/index/rebuild")
def index_rebuild(request: Request) -> RedirectResponse:
    msg = _rebuild_index()
    back = request.headers.get("referer") or "/"
    path = urlsplit(back).path if "://" in back.split("?", 1)[0] else back.split("?", 1)[0]
    return _redirect(path if _safe_local_path(path) else "/", msg=msg)


@app.api_route("/healthz", methods=["GET", "HEAD"])
def healthz() -> JSONResponse:
    return JSONResponse({"ok": True, "version": __version__})


@app.get("/snapshot/new", response_class=HTMLResponse)
def snapshot_source_page(request: Request) -> HTMLResponse:
    source = sources_registry.active_source()
    status = source.status()
    programmes = []
    if status.state == "ready":
        try:
            programmes = source.list_programmes()
        except Exception as exc:  # noqa: BLE001 — the page degrades, never 500s
            status = SourceStatus(status.kind, "not_configured", str(exc))
    return _render(request, "snapshot_source.html", source_status=status,
                   programmes=programmes)


@app.post("/snapshot/create")
def snapshot_create(programme_id: str = Form(""), academic_year: str = Form(""),
                    label: str = Form(""), semester: str = Form(""),
                    block: str = Form("")) -> RedirectResponse:
    source = sources_registry.active_source()
    status = source.status()
    if status.state != "ready":
        return _redirect("/snapshot/new", msg="Creating snapshots is not configured. "
                         + status.detail)
    programme_id = programme_id.strip()
    academic_year = academic_year.strip()
    if not re.fullmatch(r"[0-9]{1,12}", programme_id):
        return _redirect("/snapshot/new", msg="Invalid programme id: expected 1-12 digits.")
    if academic_year and not re.fullmatch(r"[0-9]{4}-[0-9]{4}", academic_year):
        return _redirect("/snapshot/new", msg="Invalid academic year: expected YYYY-YYYY.")
    label, semester, block = label.strip(), semester.strip(), block.strip()
    if len(label) > 60 or not label.isprintable():
        return _redirect("/snapshot/new",
                         msg="Invalid label: at most 60 printable characters.")
    for what, value in (("semester", semester), ("block", block)):
        if len(value) > 60 or not value.isprintable():
            return _redirect("/snapshot/new",
                             msg=f"Invalid {what}: at most 60 printable characters.")
    try:
        snapshot_ingest.check_rate()
    except snapshot_ingest.SnapshotRateLimited as exc:
        return _redirect("/snapshot/new", msg=str(exc))
    if jobs.running_snapshot_count() >= jobs.MAX_RUNNING_JOBS:
        return _redirect("/snapshot/new",
                         msg="Too many snapshot jobs are already running - wait "
                             "for one to finish before starting another.")
    try:
        job = jobs.start_snapshot(source, SnapshotRequest(
            programme_id=programme_id, academic_year=academic_year, label=label,
            semester=semester, block=block))
    except jobs.SnapshotCapacityError as exc:
        return _redirect("/snapshot/new", msg=str(exc))
    return _redirect(f"/jobs/{job.id}")
