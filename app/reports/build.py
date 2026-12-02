from __future__ import annotations

from app.reports.doc import ReportDoc
from app.reports.spec import ReportSpec, validate_spec
from app.reports.build_checks import _build_checks
from app.reports.build_diff import _build_diff


def build(spec: ReportSpec) -> ReportDoc:
    validate_spec(spec)
    return _build_checks(spec) if spec.kind == "checks" else _build_diff(spec)
