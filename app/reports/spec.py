from __future__ import annotations

from dataclasses import dataclass, field

from app.store import archive
from app.validation import selection

ALL_RULES: frozenset[str] = frozenset(selection.available_ids())


def default_rules() -> frozenset[str]:
    from app.validation.engine import discover_rules
    return frozenset(
        m.RULE["id"] for m in discover_rules(only=ALL_RULES)
        if m.RULE.get("default_in_reports", True))


def _default_active_rules() -> frozenset[str]:
    return default_rules() & selection.selected_ids()


KINDS = ("checks", "diff")
PAGE_SIZES = ("a4", "a4-landscape", "a3", "a3-landscape", "a2", "a2-landscape")
VERDICTS = frozenset({"fail", "warn", "manual", "pass", "na", "error"})


MAX_COURSE_CODES = 500
MAX_COURSE_CODE_LEN = 64


class SpecError(ValueError): ...


def check_course_codes(codes) -> None:
    codes = tuple(codes)
    if len(codes) > MAX_COURSE_CODES:
        raise SpecError(f"Too many courses selected ({len(codes)}); "
                        f"at most {MAX_COURSE_CODES} per report.")
    for c in codes:
        if len(c) > MAX_COURSE_CODE_LEN:
            raise SpecError(f"A course code is too long ({len(c)} characters); "
                            f"at most {MAX_COURSE_CODE_LEN}.")
        if not c.isprintable():
            raise SpecError(f"A course code contains characters that cannot "
                            f"be printed: {ascii(c)}.")


@dataclass(frozen=True)
class ReportSpec:
    kind: str
    snapshot_a: str
    snapshot_b: str = ""
    course_codes: tuple[str, ...] = ()
    rules: frozenset[str] = field(default_factory=_default_active_rules)
    include_verdicts: frozenset[str] = frozenset(VERDICTS)
    page_size: str = "a3-landscape"
    hide_acknowledged: bool = False
    include_scope_notes: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "course_codes",
                           tuple(dict.fromkeys(self.course_codes)))


def _require_snapshot(dump_id: str, *, need_validation: bool) -> None:
    if not dump_id:
        raise SpecError("No snapshot selected.")
    dump = archive.get_dump(dump_id)
    if dump is None:
        raise SpecError(f"Unknown snapshot: {dump_id!r}.")
    status = str((dump.manifest() or {}).get("status") or "")
    if not status.startswith("complete"):
        raise SpecError(
            f"Snapshot {dump_id} has status {status or 'unknown'!r}, not "
            "complete. A partial snapshot holds a partial course set, so a "
            "report over it would under-report.")
    try:
        has_model = bool(dump.model())
    except (archive.UnsupportedVocabulary, archive.DumpInProgress) as exc:
        raise SpecError(f"Snapshot {dump_id} cannot be read: {exc}.") from exc
    if not has_model:
        raise SpecError(
            f"Snapshot {dump_id} has no model. A report over it would list "
            "no course at all.")
    if need_validation and not dump.validation():
        raise SpecError(
            f"Snapshot {dump_id} has no validation.json. A checks report over "
            "an unvalidated snapshot would read as clean.")


def validate_spec(spec: ReportSpec) -> None:
    if spec.kind not in KINDS:
        raise SpecError(f"Unknown report kind: {spec.kind!r}.")
    if spec.page_size not in PAGE_SIZES:
        raise SpecError(f"Unknown page size: {spec.page_size!r}.")
    unknown = sorted(spec.rules - ALL_RULES)
    if unknown:
        raise SpecError(f"Unknown rule id(s): {', '.join(unknown)}.")
    check_course_codes(spec.course_codes)
    if spec.kind == "checks":
        if not spec.rules:
            raise SpecError("Select at least one rule.")
        off = sorted(spec.rules - selection.selected_ids())
        if off:
            raise SpecError(
                f"{', '.join(off)} {'is' if len(off) == 1 else 'are'} not selected "
                "(the active check selection leaves it out); a report cannot cover it.")
    bad_verdicts = sorted(spec.include_verdicts - VERDICTS)
    if bad_verdicts:
        raise SpecError(f"Unknown verdict(s): {', '.join(bad_verdicts)}.")
    if spec.kind == "checks" and not spec.include_verdicts:
        raise SpecError("Select at least one verdict.")

    _require_snapshot(spec.snapshot_a, need_validation=spec.kind == "checks")
    if spec.kind == "checks":
        ran = set(selection.run_ids_of(archive.get_dump(spec.snapshot_a).validation() or {}))
        missing = sorted(spec.rules - ran)
        if missing:
            raise SpecError(
                f"{', '.join(missing)} {'was' if len(missing) == 1 else 'were'} not run "
                f"for snapshot {spec.snapshot_a} - re-run validation.")
    if spec.kind == "diff":
        if not spec.snapshot_b:
            raise SpecError("A diff report needs two snapshots.")
        if spec.snapshot_b == spec.snapshot_a:
            raise SpecError("A diff report needs two DIFFERENT snapshots.")
        _require_snapshot(spec.snapshot_b, need_validation=False)
