from __future__ import annotations

import hmac
import re
from typing import Any, Callable, Optional

from fastapi import APIRouter, Request
from fastapi.exception_handlers import (http_exception_handler,
                                        request_validation_exception_handler)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import __version__, config
from app.store import archive
from app.store.archive import Dump

router = APIRouter(prefix="/api/v1", tags=["api-v1"])


class APIError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _ok(data: Any, status: int = 200) -> JSONResponse:
    return JSONResponse({"ok": True, "data": data}, status_code=status)


def _err(status: int, message: str) -> JSONResponse:
    return JSONResponse({"ok": False, "error": {"status": status, "message": message}},
                        status_code=status)


async def _api_error_handler(request: Request, exc: APIError) -> JSONResponse:
    return _err(exc.status, exc.message)


def _is_api_path(request: Request) -> bool:
    path = request.url.path
    return path == router.prefix or path.startswith(router.prefix + "/")


async def _http_error_handler(request: Request, exc: StarletteHTTPException):
    if not _is_api_path(request):
        return await http_exception_handler(request, exc)
    response = _err(exc.status_code, str(exc.detail))
    for name, value in (getattr(exc, "headers", None) or {}).items():
        response.headers[name] = value
    return response


async def _validation_error_handler(request: Request, exc: RequestValidationError):
    if not _is_api_path(request):
        return await request_validation_exception_handler(request, exc)
    return _err(422, "Invalid request parameters.")


def _require_token(request: Request) -> None:
    token = config.API_TOKEN
    if not token:
        raise APIError(503, "JSON API is disabled: set CURRICULOOM_API_TOKEN "
                            "to enable it.")
    header = request.headers.get("authorization", "")
    scheme, _, presented = header.partition(" ")
    if scheme.lower() != "bearer" or not presented \
            or not hmac.compare_digest(presented.encode(), token.encode()):
        raise APIError(401, "Missing or invalid bearer token.")


_DUMP_ID_RE = re.compile(r"^\d{8}T\d{6}Z__[a-z]{1,20}-\d{1,12}(?:__[a-z0-9-]+)?(?:-\d+)?$")
_COURSE_CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$")


def _valid_dump(dump_id: str) -> Dump:
    if not _DUMP_ID_RE.match(dump_id or ""):
        raise APIError(404, f"Unknown dump: {dump_id!r}")
    dump = archive.get_dump(dump_id)
    if dump is None:
        raise APIError(404, f"Unknown dump: {dump_id!r}")
    return dump


def _valid_code(code: str) -> str:
    if not _COURSE_CODE_RE.match(code or ""):
        raise APIError(404, f"Unknown course: {code!r}")
    return code


@router.get("/health")
def health() -> JSONResponse:
    """Liveness + a cheap snapshot of the archive. Unauthenticated on purpose so
    a load balancer / uptime check needs no token."""
    dumps = archive.list_dumps()
    return _ok({
        "version": __version__,
        "dumps": len(dumps),
        "index": {"exists": config.INDEX_DB.exists(),
                   "path": config.INDEX_DB.name},
        "auth_required": bool(config.API_TOKEN),
    })


def _dump_row(dump: Dump) -> dict:
    m = dump.manifest()
    return {
        "id": dump.dump_id,
        "timestamp": m.get("finished_at") or m.get("started_at"),
        "programme_id": m.get("programme_id"),
        "label": m.get("label") or "",
        "programme": (m.get("programme") or {}).get("name") or "",
        "status": m.get("status") or "",
        "has_model": (dump.path / "model.json").is_file(),
        "has_validation": (dump.path / "validation.json").is_file(),
        "supported": dump.supported(),
    }


@router.get("/dumps")
def list_dumps(request: Request) -> JSONResponse:
    _require_token(request)
    rows = [_dump_row(d) for d in archive.list_dumps()]
    return _ok({"dumps": rows, "count": len(rows)})


@router.get("/dumps/{dump_id}")
def dump_detail(request: Request, dump_id: str) -> JSONResponse:
    _require_token(request)
    dump = _valid_dump(dump_id)
    m = dump.manifest()
    model = dump.model()
    files = sorted(p.name for p in dump.raw_dir.glob("*.json")) \
        if dump.raw_dir.is_dir() else []
    return _ok({
        "id": dump.dump_id,
        "manifest": {
            "status": m.get("status"),
            "programme_id": m.get("programme_id"),
            "label": m.get("label") or "",
            "started_at": m.get("started_at"),
            "finished_at": m.get("finished_at"),
            "programme": m.get("programme") or {},
            "curricula": m.get("curricula") or [],
            "counts": m.get("counts") or {},
            "source_user": m.get("source_user") or {},
            "errors": m.get("errors") or [],
        },
        "files": {
            "raw": files,
            "raw_count": len(files),
            "has_model": bool(model),
            "has_validation": bool(dump.validation()),
        },
        "model_counts": (model.get("counts") or {}) if model else {},
    })


@router.get("/dumps/{dump_id}/model")
def dump_model(request: Request, dump_id: str) -> JSONResponse:
    _require_token(request)
    dump = _valid_dump(dump_id)
    model = dump.model()
    if not model:
        raise APIError(404, f"Dump {dump_id!r} has no model.json; it cannot be used. Create a new snapshot.")
    return _ok(model)


@router.get("/dumps/{dump_id}/validation")
def dump_validation(request: Request, dump_id: str) -> JSONResponse:
    """The validation report. Prefer the stored validation.json; only if it is
    missing do we run the engine (and persist it), so this endpoint is cheap on
    the common path and self-healing on the rare one."""
    _require_token(request)
    dump = _valid_dump(dump_id)
    report = dump.validation()
    if not report:
        from app.validation.engine import refusal
        why = refusal(dump)
        if why:
            raise APIError(409, why)
        from app.validation.engine import run_validation
        try:
            report = run_validation(dump)
        except RuntimeError as e:
            raise APIError(409, str(e))
        dump.write_validation(report)
    from app import coverage
    scope = coverage.with_scope(report.get("summary"), dump.manifest())
    if scope.get("scope_narrowed"):
        report = {**report, "summary": scope}
    return _ok(report)


@router.get("/courses")
def list_courses(request: Request) -> JSONResponse:
    _require_token(request)
    from app.web.views.courses import _courses_index
    from app.web.backends import courses_view
    if not courses_view:
        raise APIError(503, "Course views are unavailable (app.report failed to load).")
    ay = request.query_params.get("ay", "")
    rows, years = _courses_index(ay)
    return _ok({"courses": rows, "count": len(rows), "academic_year": ay or None,
                "years": years})


def _matrix_json(matrix: Optional[dict]) -> Optional[dict]:
    if not matrix:
        return None
    couples: Callable[[str, str], bool] = matrix.get("couples") or (lambda g, i: False)
    rows = matrix.get("rows") or []
    cols = matrix.get("cols") or []
    grid = [[bool(couples(r["goal_id"], c["ilo_id"])) for c in cols] for r in rows]
    return {"rows": rows, "cols": cols,
            "orphan_ilo_ids": matrix.get("orphan_ilo_ids") or [], "grid": grid}


@router.get("/courses/{code}")
def course_detail(request: Request, code: str) -> JSONResponse:
    """One course across snapshots: the by-rule findings pivot, resolved field
    values, assessments and the CILO-ILO matrix — the exact helpers /courses/{code}
    renders, re-projected to JSON."""
    _require_token(request)
    code = _valid_code(code)
    from app.web.views.values import _assessment_summary
    from app.web.views.courses import (
        _course_field_rows, _course_findings_by_rule)
    from app.years import sort_academic_years
    from app.web.views.findings import (
        _course_history, _dump_year, _exclusion_lookup, _prev_year_label, _prev_year_verdicts)
    from app.report import cilo_ilo_matrix, courses_view
    from app.diff import find_course
    from app.validation.context import ModelContext

    if not (courses_view and cilo_ilo_matrix and find_course):
        raise APIError(503, "Course views are unavailable.")
    history = _course_history(code)
    if not history:
        raise APIError(404, f"Unknown course: {code!r}")
    years_available = sort_academic_years(h.get("year") for h in history)
    chosen = None
    if years_available:
        chosen = next((h for h in history if h.get("year") == years_available[0]),
                      None)
    chosen = chosen or history[0]
    snap = chosen["snapshot_id"]
    dump = archive.get_dump(snap)
    model = dump.model() if dump else {}
    course = find_course(model, code) if model else None
    if not course:
        raise APIError(404, f"Unknown course: {code!r}")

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

    return _ok({
        "code": code,
        "name": course.get("name") or code,
        "course_id": course["id"],
        "snapshot_id": snap,
        "programme": ctx.programme_name(),
        "worst": worst_status,
        "by_status": by_status,
        "has_validation": has_val,
        "n_findings": len(findings),
        "previous_academic_year": _prev_year_label(_dump_year(dump, model)) or None,
        "has_previous_snapshot": _prev_year_verdicts(
            code, _dump_year(dump, model)) is not None,
        "findings_by_rule": _course_findings_by_rule(
            findings, record_kinds,
            course_code=str(ctx.value(course, "course_code") or code).strip(),
            state=_exclusion_lookup(_dump_year(dump, model)),
            all_rules=report.get("rules") or None,
            prev_verdicts=_prev_year_verdicts(code, _dump_year(dump, model))),
        "fields": _course_field_rows(ctx, course),
        "assessments": _assessment_summary(ctx, course),
        "matrix": _matrix_json(matrix),
        "history": history,
    })


@router.get("/courses/{code}/diff")
def course_diff_json(request: Request, code: str, a: str = "", b: str = "",
                     format: str = "") -> JSONResponse:
    """Diff one course between two snapshots (defaulting to its two newest, older
    side on ``a`` — see ``diff.default_diff_pair``). With
    ``?format=markdown`` the same diff is rendered via ``to_markdown`` and
    returned as a ``markdown`` string inside the envelope."""
    _require_token(request)
    code = _valid_code(code)
    from app.diff import (course_diff, default_diff_pair, snapshots_with_course,
                          to_markdown)
    if not (course_diff and snapshots_with_course):
        raise APIError(503, "Course diff is unavailable.")
    snaps = snapshots_with_course(code)
    if not snaps:
        raise APIError(404, f"Unknown course: {code!r}")
    ids = [s["snapshot_id"] for s in snaps]
    default_a, default_b = default_diff_pair(snaps)
    a = a or default_a
    b = b or default_b
    if a not in ids and b not in ids:
        raise APIError(400, "At least one of 'a' and 'b' must be a snapshot "
                            f"that contains course {code!r}.")
    try:
        diff = course_diff(code, a, b)
    except Exception as e:  # noqa: BLE001 — a bad side is a 400, not a 500
        raise APIError(400, str(e))
    if format == "markdown":
        return _ok({"code": code, "a": a, "b": b,
                    "markdown": to_markdown(diff) if to_markdown else ""})
    return _ok(diff)


@router.get("/jobs/{job_id}")
def job_status(request: Request, job_id: str) -> JSONResponse:
    _require_token(request)
    from app.ui import jobs
    job = jobs.get(job_id)
    if not job:
        raise APIError(404, f"Unknown job: {job_id!r}")
    return _ok(job.snapshot())


@router.get("/rules")
def list_rules(request: Request) -> JSONResponse:
    """The catalogue of validation rules, read from each rule module's own ``RULE``
    metadata (id/title/checklist/group/order/description) — never hardcoded here,
    so it stays in lockstep with the rules themselves.

    Sorted by ID on purpose: this is a catalogue a client looks rules up in, not a
    report. The report's own order is `RULE["order"]`, exposed here so a client
    can reproduce it without hardcoding anything.
    """
    _require_token(request)
    from app.validation import selection
    from app.validation.engine import discover_rules
    rules = []
    for mod in sorted(discover_rules(only=selection.selected_ids()), key=lambda m: m.RULE["id"]):
        meta = mod.RULE
        rules.append({
            "id": meta.get("id"),
            "title": meta.get("title"),
            "source": meta.get("checklist") or "",
            "group": meta.get("group") or "reviewer",
            "order": meta.get("order"),
            "description": meta.get("description") or "",
        })
    return _ok({"rules": rules, "count": len(rules)})


def register(app) -> None:
    app.add_exception_handler(APIError, _api_error_handler)
    app.add_exception_handler(StarletteHTTPException, _http_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)
    app.include_router(router)
