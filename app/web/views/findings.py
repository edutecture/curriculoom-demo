from __future__ import annotations

import threading
import time
from typing import Optional

from app import config
from app.store import archive
from app.store.archive import Dump
from app.findings import finding_key, record_link
from app.web.backends import (
    _boilerplate, _worst, courses_view, dump_academic_year, find_course, overrides_store,
    snapshot_year, snapshots_with_course,
)
from app.web.views.values import _evidence_rows
from app.validation.context import ModelContext


_NOTHING_TO_ACKNOWLEDGE = ("pass", "na")


def _ack_offered(status, excluded: bool) -> bool:
    return bool(excluded) or status not in _NOTHING_TO_ACKNOWLEDGE


_AUDIT_MESSAGE_MAX = 300
_ACK_NOTE_MAX = 300


def _acknowledgeable(dump: Dump) -> dict:
    keys: dict = {}
    if not courses_view:
        return keys
    try:
        view = courses_view(dump.model() or {}, dump.validation() or {})
    except Exception:  # noqa: BLE001 - an unreadable snapshot offers no keys
        return keys
    for c in view.get("courses", []):
        code = str(c.get("code") or "").strip()
        if not code:
            continue
        for f in c.get("findings", []):
            key = (code, f.get("rule_id") or "", finding_key(f))
            known = keys.get(key)
            if known is None:
                keys[key] = {"status": f.get("status") or "",
                             "message": str(f.get("message") or "")}
            else:
                known["status"] = _worst_status([known["status"], f.get("status")])
    return keys


_ACK_CHANGES: list[float] = []
_ACK_CHANGES_LOCK = threading.Lock()


def _ack_change_allowed() -> bool:
    cap = config.MAX_ACK_CHANGES_PER_HOUR
    if cap <= 0:
        return True
    now = time.monotonic()
    with _ACK_CHANGES_LOCK:
        while _ACK_CHANGES and now - _ACK_CHANGES[0] > 3600:
            _ACK_CHANGES.pop(0)
        if len(_ACK_CHANGES) >= cap:
            return False
        _ACK_CHANGES.append(now)
        return True


def _exclusion_lookup(academic_year: str):
    cache: dict[str, tuple[dict, dict]] = {}
    prev_ay = (overrides_store.prev_academic_year(academic_year)
               if (overrides_store and academic_year) else None)

    def state(course_code: str, rule_id: str, finding_key: str) -> tuple[bool, bool]:
        if not (overrides_store and academic_year and course_code):
            return (False, False)
        if course_code not in cache:
            try:
                cur = overrides_store.overrides_for(academic_year, course_code)
                prev = (overrides_store.overrides_for(prev_ay, course_code,
                                                      any_case=True)
                        if prev_ay else {})
            except Exception:  # noqa: BLE001
                cur = prev = {}
            cache[course_code] = (cur, prev)
        cur, prev = cache[course_code]
        cur_rec = cur.get((rule_id, finding_key))
        prev_rec = prev.get((rule_id, finding_key))
        return (bool(cur_rec and cur_rec.get("active")),
                bool(prev_rec and prev_rec.get("active")))

    def note(course_code: str, rule_id: str, finding_key: str) -> str:
        cur = cache.get(course_code, ({}, {}))[0]
        record = cur.get((rule_id, finding_key)) or {}
        return str(record.get("note") or "") if record.get("active") else ""

    state.note = note            # type: ignore[attr-defined]
    return state


def _note_of(state, course_code: str, rule_id: str, finding_key: str) -> str:
    note = getattr(state, "note", None)
    return note(course_code, rule_id, finding_key) if note else ""


def _prev_year_label(academic_year: str) -> str:
    if not (overrides_store and academic_year):
        return ""
    try:
        return overrides_store.prev_academic_year(academic_year) or ""
    except Exception:  # noqa: BLE001 — a store hiccup must never 500 a page
        return ""


def _prev_year_verdicts(code: str, academic_year: str,
                        programme: str = "") -> Optional[dict]:
    if not (courses_view and find_course and academic_year):
        return None
    prev_ay = _prev_year_label(academic_year)
    if not prev_ay:
        return None
    for entry in _course_history(code):
        if entry.get("year") != prev_ay:
            continue
        if programme and (entry.get("programme") or "") != programme:
            continue
        dump = archive.get_dump(entry.get("snapshot_id") or "")
        if not dump:
            continue
        model = dump.model()
        report = dump.validation() or {}
        if not (model and report.get("rules")):
            continue
        course = find_course(model, code)
        if not course:
            continue
        try:
            cv = courses_view(model, report)
        except Exception:  # noqa: BLE001 — a broken prior snapshot is "no data"
            return None
        out: dict = {}
        for c in cv.get("courses", []):
            if c.get("course_id") != course["id"]:
                continue
            for f in c.get("findings") or []:
                key = (f.get("rule_id") or "", finding_key(f))
                out[key] = _worst_status([out.get(key), f.get("status")])
            break
        return out
    return None


def _finding_course_codes(model: dict, report: dict) -> dict:
    if not courses_view:
        return {}
    codes: dict[tuple, set] = {}
    try:
        for c in courses_view(model, report).get("courses", []):
            code = c.get("code")
            if not code:
                continue
            for f in c.get("findings", []):
                k = (f.get("rule_id"), f.get("scope"), f.get("scope_name"))
                codes.setdefault(k, set()).add(code)
    except Exception:  # noqa: BLE001 — a broken model never breaks the report page
        return {}
    return {k: sorted(v) for k, v in codes.items()}


def _report_vm(dump: Dump, status_filter: str = "") -> Optional[dict]:
    report = dump.validation()
    if not report:
        return None
    model = dump.model()
    ctx = ModelContext(model)
    record_kinds = {r["id"]: ctx.kind_of(r) for r in ctx.records()}
    academic_year = _dump_year(dump, model)
    codes_of = _finding_course_codes(model, report)
    state = _exclusion_lookup(academic_year)
    acknowledged: dict[str, int] = {"findings": 0}
    rules = []
    for rule in report.get("rules", []):
        findings = []
        for f in rule.get("findings", []):
            scope = f.get("scope") or ""
            rid = f.get("rule_id") or rule.get("id")
            codes = codes_of.get((rid, f.get("scope"), f.get("scope_name")), [])
            course_code = codes[0] if len(codes) == 1 else ""
            fk = finding_key(f)
            if len(codes) > 1:
                states = [(c, state(c, rid, fk)) for c in codes]
                acknowledged_for = [c for c, (now, _prev) in states if now]
                excluded = len(acknowledged_for) == len(codes)
                prev_excluded = all(prev for _c, (_now, prev) in states)
            else:
                excluded, prev_excluded = state(course_code, rid, fk)
                acknowledged_for = [course_code] if excluded else []
            note = (_note_of(state, course_code, rid, fk)
                    if excluded and course_code else "")
            if excluded:
                status = f.get("status") or "na"
                acknowledged[status] = acknowledged.get(status, 0) + 1
                acknowledged["findings"] += 1
            if status_filter and f.get("status") != status_filter:
                continue
            findings.append({
                **f,
                "rule_id": rid,
                **dict(zip(("record_id", "record_kind"), record_link(scope, record_kinds))),
                "evidence_rows": _evidence_rows(f.get("evidence") or {}),
                "course_code": course_code,
                "course_codes": codes,
                "acknowledged_for": acknowledged_for,
                "finding_key": fk,
                "can_exclude": bool(course_code) and _ack_offered(
                    f.get("status"), excluded),
                "excluded": excluded,
                "note": note,
                "prev_excluded": prev_excluded,
                "copy_text": _boilerplate(f) if _boilerplate else "",
            })
        if status_filter and not findings:
            continue
        rules.append({**rule, "findings": findings})
    return {**report, "rules": rules, "academic_year": academic_year,
            "acknowledged": acknowledged}

def _worst_status(statuses) -> str:
    statuses = [s for s in statuses if s]
    if _worst:
        return _worst(statuses)
    order = {"fail": 0, "error": 1, "warn": 2, "manual": 3, "pass": 4, "na": 5}
    return min(statuses, key=lambda s: order.get(s, 99)) if statuses else "na"


def _dump_year(dump, model: dict) -> str:
    if dump_academic_year:
        return dump_academic_year(dump, model)
    return snapshot_year(model) if snapshot_year else ""


def _course_history(code: str) -> list[dict]:
    return snapshots_with_course(code) if snapshots_with_course else []


