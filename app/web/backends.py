from __future__ import annotations




try:
    from app.report import (assessments_per_ilo, cilo_ilo_matrix,
                            courses_view, ilo_course_coverage)
except Exception:  # noqa: BLE001 — includes ImportError by design
    courses_view = cilo_ilo_matrix = None  # type: ignore[assignment]
    assessments_per_ilo = ilo_course_coverage = None  # type: ignore[assignment]
try:
    from app.diff import (_md_cell as md_cell, course_diff, course_key,
                          default_diff_pair,
                          dump_academic_year, field_display_name, find_course,
                          ordered_pair,
                          resolve_value, snapshot_pair_diff, snapshot_year,
                          snapshots_with_course, to_markdown, value_pair,
                          word_diff, word_tokens)
except Exception:  # noqa: BLE001
    course_diff = find_course = snapshot_year = snapshots_with_course = to_markdown = None  # type: ignore[assignment]
    dump_academic_year = snapshot_pair_diff = md_cell = None  # type: ignore[assignment]
    field_display_name = None  # type: ignore[assignment]
    default_diff_pair = ordered_pair = None  # type: ignore[assignment]
    resolve_value = value_pair = word_diff = word_tokens = None  # type: ignore[assignment]

    def course_key(code) -> str:  # type: ignore[misc]
        return code.strip().casefold() if isinstance(code, str) else ""
try:
    from app.store import export as store_export
except Exception:  # noqa: BLE001
    store_export = None  # type: ignore[assignment]
try:
    from app.store import overrides as overrides_store
except Exception:  # noqa: BLE001
    overrides_store = None  # type: ignore[assignment]
try:
    from app.validation.engine import worst as _worst
except Exception:  # noqa: BLE001
    _worst = None  # type: ignore[assignment]
try:
    from app.reports import spec as report_spec
except Exception:  # noqa: BLE001
    report_spec = None  # type: ignore[assignment]
from app.reports import compile as _report_compile  # noqa: E402

_report_compile.check_settings()
try:
    from app.validation.messages import boilerplate as _boilerplate, \
        copy_all as _copy_all
except Exception:  # noqa: BLE001
    _boilerplate = _copy_all = None  # type: ignore[assignment]
