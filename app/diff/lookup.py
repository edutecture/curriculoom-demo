from __future__ import annotations

from typing import Optional

from app.validation.context import ModelContext


def course_key(code) -> str:
    return code.strip().casefold() if isinstance(code, str) else ""


def _coded_courses(model: dict) -> dict[str, tuple[str, dict]]:
    ctx = ModelContext(model)
    out: dict[str, tuple[str, dict]] = {}
    for cid in ctx.course_ids():
        record = ctx.record(cid)
        if not record:
            continue
        code = ((record.get("fields") or {}).get("course_code") or {}).get("value")
        key = course_key(code)
        if key and key not in out:
            out[key] = (code.strip(), record)
    return out


def duplicate_course_codes(model: dict) -> list[str]:
    ctx = ModelContext(model)
    first: dict[str, str] = {}
    counts: dict[str, int] = {}
    for cid in ctx.course_ids():
        record = ctx.record(cid)
        if not record:
            continue
        code = ((record.get("fields") or {}).get("course_code") or {}).get("value")
        key = course_key(code)
        if key:
            first.setdefault(key, code.strip())
            counts[key] = counts.get(key, 0) + 1
    return sorted((first[k] for k, n in counts.items() if n > 1), key=str.lower)


def find_course(model: dict, code: str) -> Optional[dict]:
    found = _coded_courses(model).get(course_key(code))
    return found[1] if found else None


