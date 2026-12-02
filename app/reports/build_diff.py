from __future__ import annotations

from typing import Optional

from app import coverage
from app.reports.doc import Block, ReportDoc, Row, Section
from app.reports.spec import ReportSpec
from app.store import archive
from app.reports.build_common import _DIFF_SUMMARY_COLUMNS, _course_key, _programme_summary_section


def _pair_courses(snap_a: str, snap_b: str) -> list[dict]:
    from app.diff import snapshot_pair_diff
    return list(snapshot_pair_diff(snap_a, snap_b).get("courses", []))


def _assessment_row_fields(entry: dict) -> list[dict]:
    if (entry.get("status") or "") == "changed":
        return [f for f in entry.get("fields", []) if f.get("changed")]
    return [f for f in entry.get("fields", [])
            if f.get("a_value") or f.get("b_value")]


def _assessment_label(entry: dict, field: dict) -> str:
    return f"Assessment: {entry.get('name') or ''} · {field.get('field') or ''}"


_WHITESPACE_NOTE = " (spaces or line breaks only)"


def _whitespace_note(field: dict) -> str:
    return (_WHITESPACE_NOTE
            if field.get("changed") and field.get("whitespace_only") else "")


def _changed_field_names(snap_a: str, snap_b: str, code: str) -> list[str]:
    from app.diff import course_diff
    d = course_diff(code, snap_a, snap_b)
    names = [str(f.get("name") or f.get("field_key") or "")
             for f in d.get("fields", []) if f.get("changed")]
    for entry in d.get("assessments_diff", []):
        names += [_assessment_label(entry, f)
                  for f in _assessment_row_fields(entry)]
    return names


_SWAPPED_NOTE = (
    "SWAPPED — you selected the LATER snapshot as A. Every column, value and "
    "mark in this report has been re-oriented to run oldest → newest, so it "
    "reads chronologically throughout; the 'Snapshot A' and 'Snapshot B' rows name the "
    "sides in the order actually printed, not in the order selected.")


def _oriented_pair(spec: ReportSpec) -> tuple[str, str, dict, bool]:
    from app.diff import snapshot_pair_diff

    pair = snapshot_pair_diff(spec.snapshot_a, spec.snapshot_b)
    if not pair.get("sides_reversed"):
        return spec.snapshot_a, spec.snapshot_b, pair, False
    return (spec.snapshot_b, spec.snapshot_a,
            snapshot_pair_diff(spec.snapshot_b, spec.snapshot_a), True)


_MATRIX_LEGEND = (
    "\u25cf = connected / assessed in both \u00b7 \u25cf+ = added in B \u00b7 "
    "\u25cb = removed in A \u00b7 empty = not present")


def _matrix_block(title: str, label_column: str, matrix: dict) -> Optional[Block]:
    rows = tuple(
        Row(cells=(str(r.get("label") or ""),
                   *(str(r.get("cells", {}).get(c, "")) for c in matrix.get("columns", ()))),
            change_kind=str(r.get("status") or ""))
        for r in matrix.get("rows", ()))
    if not rows:
        return None
    return Block(title=title,
                 columns=(label_column,) + tuple(matrix.get("columns", ())),
                 rows=rows, note=_MATRIX_LEGEND)


def _coupling_blocks(coupling: dict) -> tuple[Block, ...]:
    goals = _matrix_block("Course ILOs \u00d7 programme ILOs", "Course ILO",
                          coupling.get("goals") or {})
    assessments = _matrix_block(
        "Assessments \u00d7 assessed course goals", "Assessment",
        coupling.get("assessments") or {})
    return tuple(b for b in (goals, assessments) if b is not None)


def _diff_section(spec: ReportSpec, entry: dict,
                  labels: tuple[str, str], d: dict) -> Section:
    code = entry["code"]
    title = f"{code} — {entry.get('name') or code}"
    state = entry.get("status") or "unchanged"

    blocks = _coupling_blocks(d.get("coupling") or {})
    n = (d.get("ilo_coupling") or {}).get("reworded") or 0
    reworded = (f"{n} course ILO{'' if n == 1 else 's'} "
                f"keep{'s' if n == 1 else ''} a connection to a programme ILO "
                "whose wording changed." if n else "")

    if state in ("added", "removed"):
        side = "B" if state == "added" else "A"
        return Section(
            key=code, title=title, blocks=blocks,
            note=f"Course {state}: present only in snapshot {side}.")

    rows: list[Row] = []
    for f in d.get("fields", []):
        if not f.get("changed"):
            continue
        av, bv = str(f.get("a_value") or ""), str(f.get("b_value") or "")
        kind = "added" if not av else ("removed" if not bv else "changed")
        rows.append(Row(cells=(str(f.get("name") or f.get("field_key") or "")
                               + _whitespace_note(f), av, bv),
                        change_kind=kind,
                        listed=bool(f.get("a_goals") or f.get("b_goals"))))
    for a in d.get("assessments_diff", []):
        kind = str(a.get("status") or "changed")
        for f in _assessment_row_fields(a):
            rows.append(Row(cells=(_assessment_label(a, f) + _whitespace_note(f),
                                   str(f.get("a_value") or ""),
                                   str(f.get("b_value") or "")),
                            change_kind=kind,
                            listed=bool(f.get("a_goals") or f.get("b_goals"))))

    if not rows:
        links_changed = any(
            r.change_kind in ("added", "removed") or "added" in r.cells[1:]
            or "removed" in r.cells[1:]
            for b in blocks for r in b.rows)
        note = ("No field changed between these two snapshots; the "
                "connections shown above did." if links_changed else
                "No field changed between these two snapshots.")
        return Section(key=code, title=title, blocks=blocks,
                       note=f"{note} {reworded}".strip())
    return Section(key=code, title=title, blocks=blocks, subtitle=reworded,
                   columns=("Field", labels[0], labels[1]), rows=tuple(rows))


def _build_diff(spec: ReportSpec) -> ReportDoc:
    from app.diff import course_diff

    snap_a, snap_b, pair, swapped = _oriented_pair(spec)
    side_a, side_b = pair["a"], pair["b"]
    labels = (str(side_a.get("label") or "") or "A",
              str(side_b.get("label") or "") or "B")

    wanted = {_course_key(c) for c in spec.course_codes}
    all_courses = _pair_courses(snap_a, snap_b)
    shown_courses = [e for e in all_courses
               if not wanted or _course_key(e["code"]) in wanted]

    diffs = {e["code"]: course_diff(e["code"], snap_a, snap_b)
             for e in shown_courses}
    sections = ([_programme_summary_section(shown_courses, diffs)]
                + [_diff_section(spec, e, labels, diffs[e["code"]])
                   for e in shown_courses])
    missing: list[str] = []
    printed = {_course_key(e["code"]) for e in shown_courses}
    for code in spec.course_codes:
        if _course_key(code) not in printed:
            printed.add(_course_key(code))
            missing.append(code)
            sections.append(Section(
                key=code, title=code,
                note="This course is not present in either snapshot."))

    summary_rows = tuple(
        Row(cells=(e["code"],
                   "—" if e.get("status") in ("added", "removed")
                   else str(e.get("changes") or 0),
                   str(e.get("status") or "")),
            change_kind=str(e.get("status") or ""))
        for e in shown_courses)

    counts = {"changed": 0, "added": 0, "removed": 0, "unchanged": 0}
    for e in shown_courses:
        state = str(e.get("status") or "")
        if state in counts:
            counts[state] += 1

    programme = side_a.get("programme") or side_b.get("programme") or ""
    programme_meta = [("Programme", programme)]
    warnings: tuple[str, ...] = ()
    if not pair.get("same_programme"):
        prog_a = str(side_a.get("programme") or "") or "—"
        prog_b = str(side_b.get("programme") or "") or "—"
        programme = f"{prog_a} vs {prog_b}"
        warnings = (
            f"These two snapshots are of different programmes ({prog_a} in "
            f"snapshot A, {prog_b} in snapshot B). Courses are matched by "
            "code only, so a course that appears changed, added or removed "
            "may simply belong to the other programme.",)
        programme_meta = [("Programme A", prog_a), ("Programme B", prog_b)]
    for tag, side in (("A", side_a), ("B", side_b)):
        duplicates = side.get("duplicate_codes") or []
        if duplicates:
            warnings += (
                f"Snapshot {tag} holds more than one course with the same "
                f"code ({', '.join(duplicates)}). Only the first course with "
                "each code is compared; the others are not in this report.",)
    meta: list[tuple[str, str]] = []
    demo_sides = [tag for tag, s in (("A", side_a), ("B", side_b)) if s.get("demo")]
    if demo_sides:
        meta.append(("Data", archive.DEMO_NOTICE + (
            "" if len(demo_sides) == 2 else f" (snapshot {demo_sides[0]} only)")))
    if swapped:
        meta.append(("Side order", _SWAPPED_NOTE))
    meta += [
        ("Snapshot A", side_a.get("snapshot_id") or snap_a),
        ("A taken", str(side_a.get("when") or "")),
        ("Snapshot B", side_b.get("snapshot_id") or snap_b),
        ("B taken", str(side_b.get("when") or "")),
        *programme_meta,
        ("Courses", str(len(shown_courses))),
    ]
    for tag, snap in (("A", snap_a), ("B", snap_b)):
        d = archive.get_dump(snap)
        note = coverage.scope_note(d.manifest() if d else None)
        if note:
            meta.append((f"Scope {tag}", note.replace("Scope: ", "", 1)
                         + " (course lists may differ)"))
    if wanted:
        selection = (f"{len(shown_courses)} of {len(all_courses)} courses — this "
                     "report covers only the courses the reviewer selected.")
        if missing:
            selection += (f" A further {len(missing)} selected course(s) are "
                          "in neither snapshot and are listed with a note "
                          "below; they are not counted above.")
        meta.append(("Course selection", selection))
        if missing:
            meta.append(("Not in either snapshot", str(len(missing))))
    meta += [
        ("Changed", str(counts["changed"])),
        ("Added", str(counts["added"])),
        ("Removed", str(counts["removed"])),
        ("Unchanged", str(counts["unchanged"])),
    ]
    reworded = sum(1 for e in shown_courses
                   if (diffs[e["code"]].get("ilo_coupling") or {}).get("reworded"))
    if reworded:
        meta.append(("Programme ILO wording",
                     f"{reworded} course{'' if reworded == 1 else 's'} "
                     f"keep{'s' if reworded == 1 else ''} a connection to a "
                     "programme ILO whose wording changed (not counted as a "
                     "change of the course)"))
    return ReportDoc(title=f"Changes — {programme}".strip(" —"), kind="diff",
                     meta=tuple(meta), warnings=warnings,
                     summary_columns=_DIFF_SUMMARY_COLUMNS,
                     summary_rows=summary_rows, sections=tuple(sections))


