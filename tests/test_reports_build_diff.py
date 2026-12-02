from __future__ import annotations

import pytest
from pathlib import Path

from app.reports import build, build_diff
from app.reports.spec import ReportSpec


FIXTURE_DATA_DIR = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
DEMO_Y1 = "20260101T000000Z__programme-1000__demo"
DEMO_Y2 = "20270101T000000Z__programme-1000__demo"


@pytest.fixture
def demo_data(tmp_path, monkeypatch):
    from app import config
    if not (FIXTURE_DATA_DIR / "dumps" / DEMO_Y1).is_dir():
        pytest.skip("demo dumps not available")
    monkeypatch.setattr(config, "DATA_DIR", FIXTURE_DATA_DIR)
    monkeypatch.setattr(config, "DUMPS_DIR", FIXTURE_DATA_DIR / "dumps")
    monkeypatch.setattr(config, "OVERRIDES_DB", tmp_path / "overrides.sqlite")
    monkeypatch.setattr(config, "INDEX_DB", tmp_path / "index.sqlite")
    monkeypatch.setattr(config, "AUDIT_LOG", tmp_path / "audit.jsonl")
    return FIXTURE_DATA_DIR


def _spec(**kw) -> ReportSpec:
    return ReportSpec(kind="diff", snapshot_a=DEMO_Y1, snapshot_b=DEMO_Y2, **kw)


def test_diff_meta_names_both_snapshots(demo_data):
    doc = build.build(_spec())
    meta = dict(doc.meta)
    assert meta["Snapshot A"] == DEMO_Y1
    assert meta["Snapshot B"] == DEMO_Y2
    assert doc.kind == "diff"


def test_only_changed_fields_are_printed(demo_data):
    doc = build.build(_spec())
    changed = build_diff._changed_field_names(DEMO_Y1, DEMO_Y2, "DEMO-01")
    section = next(s for s in doc.sections if s.key == "DEMO-01")
    assert [r.cells[0] for r in section.rows] == changed
    assert all(r.change_kind in ("changed", "added", "removed")
               for r in section.rows)


def _course_section(doc):
    assert doc.sections[0].key == "programme-summary"
    return next(s for s in doc.sections[1:] if s.rows)


def test_section_columns_are_the_two_side_labels(demo_data):
    doc = build.build(_spec())
    section = _course_section(doc)
    assert section.columns[0] == "Field"
    assert section.columns[1] != section.columns[2]


def test_unchanged_courses_get_a_note_not_an_empty_table(demo_data):
    doc = build.build(_spec())
    quiet = [s for s in doc.sections if not s.rows]
    for s in quiet:
        assert s.note, f"section {s.key} has neither rows nor a note"


def test_a_course_on_only_one_side_is_added_or_removed(demo_data, monkeypatch):
    real = build_diff._pair_courses

    def fake(a, b):
        rows = list(real(a, b))
        return rows + [{"code": "DEMO-GONE", "name": "Retired Course",
                        "status": "removed", "changes": 0}]

    monkeypatch.setattr(build_diff, "_pair_courses", fake)
    doc = build.build(_spec())
    gone = next(s for s in doc.sections if s.key == "DEMO-GONE")
    assert "removed" in gone.note.lower() or gone.rows
    assert not gone.rows
    assert gone.note.lower().startswith("course removed")
    assert "only in snapshot a" in gone.note.lower()


def test_course_selection_limits_the_diff(demo_data):
    doc = build.build(_spec(course_codes=("DEMO-01",)))
    assert [s.key for s in doc.sections] == ["programme-summary", "DEMO-01"]


def test_the_summary_counts_changed_added_removed(demo_data):
    doc = build.build(_spec())
    assert doc.summary_columns[0] == "Course"
    assert set(doc.summary_columns[1:]) == {"Changes", "State"}
    by_code = {r.cells[0]: r for r in doc.summary_rows}
    assert set(by_code) == {"DEMO-01", "DEMO-02", "DEMO-03"}
    changed = by_code["DEMO-01"]
    assert changed.cells == ("DEMO-01", "2", "changed")
    assert changed.change_kind == "changed"
    quiet = by_code["DEMO-02"]
    assert quiet.cells == ("DEMO-02", "0", "unchanged")
    assert quiet.change_kind == "unchanged"


def test_only_changed_assessment_properties_become_rows():
    entry = {"name": "Written Exam", "status": "changed", "fields": [
        {"field": "weight %", "a_value": "40", "b_value": "60",
         "changed": True},
        {"field": "minimum grade", "a_value": "50", "b_value": "50",
         "changed": False},
    ]}
    assert [f["field"] for f in build_diff._assessment_row_fields(entry)] \
        == ["weight %"]


def test_an_added_assessment_prints_every_property_carrying_a_value():
    entry = {"name": "New Exam", "status": "added", "fields": [
        {"field": "weight %", "a_value": "", "b_value": "100",
         "changed": False},
        {"field": "minimum grade", "a_value": "", "b_value": "",
         "changed": False},
    ]}
    assert [f["field"] for f in build_diff._assessment_row_fields(entry)] \
        == ["weight %"]


def test_a_narrowed_report_counts_only_what_it_prints_and_says_so(demo_data):
    doc = build.build(_spec(course_codes=("DEMO-02",)))
    meta = dict(doc.meta)
    assert meta["Courses"] == "1"
    assert meta["Changed"] == "0"
    assert meta["Unchanged"] == "1"
    assert "of 3" in meta["Course selection"]

    full = dict(build.build(_spec()).meta)
    assert "Course selection" not in full
    assert full["Courses"] == "3"
    assert full["Changed"] == "1"
    assert full["Unchanged"] == "2"


def _pretend_later(monkeypatch, later: str) -> None:
    from app import diff as diff_mod
    real = diff_mod.snapshot_pair_diff
    monkeypatch.setattr(
        diff_mod, "snapshot_pair_diff",
        lambda a, b: {**real(a, b), "sides_reversed": a == later})


def test_the_demo_pair_is_not_reversed_by_the_real_computation(demo_data):
    from app import diff as diff_mod
    assert diff_mod.snapshot_pair_diff(DEMO_Y2, DEMO_Y1)["sides_reversed"] is False
    assert diff_mod.snapshot_pair_diff(DEMO_Y1, DEMO_Y2)["sides_reversed"] is False


def test_a_reversed_selection_is_rebuilt_chronologically(
        demo_data, monkeypatch):
    normal = build.build(_spec())
    _pretend_later(monkeypatch, DEMO_Y2)
    doc = build.build(ReportSpec(kind="diff", snapshot_a=DEMO_Y2,
                                 snapshot_b=DEMO_Y1))

    meta = dict(doc.meta)
    assert meta["Snapshot A"] == DEMO_Y1
    assert meta["Snapshot B"] == DEMO_Y2
    assert doc.meta[0][0] == "Side order"
    assert "swapped" in meta["Side order"].lower()

    section = _course_section(doc)
    assert section.columns[1].startswith("OLD")
    assert section.columns[2].startswith("NEW")

    def by_label(d):
        s = next(x for x in d.sections if x.key == "DEMO-01")
        return {r.cells[0]: (tuple(r.cells[1:]), r.change_kind) for r in s.rows}

    assert by_label(doc) and by_label(doc) == by_label(normal)


def test_change_kind_is_computed_in_the_oriented_direction():
    def fake_course_diff(a, b):
        return {"fields": [{"field_key": "entry", "name": "Entry requirement",
                            "a_value": "only in X" if a == "X" else "",
                            "b_value": "only in X" if b == "X" else "",
                            "changed": True}],
                "assessments_diff": []}

    entry = {"code": "C1", "name": "C1", "status": "changed"}
    old_side = build_diff._diff_section(_spec(), entry, ("older", "newer"),
                                   fake_course_diff("X", "Y"))
    assert old_side.rows[0].change_kind == "removed"
    new_side = build_diff._diff_section(_spec(), entry, ("older", "newer"),
                                   fake_course_diff("Y", "X"))
    assert new_side.rows[0].change_kind == "added"


def test_the_normal_ordering_keeps_the_old_new_labels(demo_data):
    doc = build.build(_spec())
    assert "Side order" not in dict(doc.meta)
    section = _course_section(doc)
    assert section.columns[1].startswith("OLD")
    assert section.columns[2].startswith("NEW")


def test_diff_cells_are_escaped_by_the_renderer_not_the_builder(demo_data):
    doc = build.build(_spec())
    for s in doc.sections:
        for r in s.rows:
            assert "\\|" not in "".join(r.cells)


def test_section_carries_both_matrices_before_field_rows(demo_data):
    doc = build.build(_spec(course_codes=("DEMO-01",)))
    section = next(s for s in doc.sections if s.key == "DEMO-01")
    assert [b.title for b in section.blocks] == [
        "Course ILOs × programme ILOs",
        "Assessments × assessed course goals"]
    assert section.rows, "field rows still present"
    assert section.columns[0] == "Field"


def test_matrix_cells_carry_state_values_and_status_kinds(demo_data):
    doc = build.build(_spec(course_codes=("DEMO-01",)))
    section = next(s for s in doc.sections if s.key == "DEMO-01")
    goals_block = section.blocks[0]
    assert goals_block.columns[0] == "Course ILO"
    assert goals_block.rows[0].cells[0] == "A-1"
    assert all(c in ("coupled", "added", "removed", "")
               for r in goals_block.rows for c in r.cells[1:])
    assert all(r.change_kind in ("unchanged", "added", "removed")
               for b in section.blocks for r in b.rows)


def test_matrix_skipped_when_the_domain_is_empty_on_both_sides(
        demo_data, monkeypatch):
    from app import diff as diff_mod
    real = diff_mod.course_diff

    def no_coupling(code, a, b):
        d = real(code, a, b)
        d["coupling"] = {"goals": {"columns": [], "rows": []},
                         "assessments": {"columns": [], "rows": []}}
        return d

    monkeypatch.setattr(diff_mod, "course_diff", no_coupling)
    doc = build.build(_spec(course_codes=("DEMO-01",)))
    section = next(s for s in doc.sections if s.key == "DEMO-01")
    assert section.blocks == ()


def test_matrix_renders_even_when_no_field_changed(demo_data, monkeypatch):
    from app import diff as diff_mod
    real = diff_mod.course_diff

    def quiet(code, a, b):
        d = real(code, a, b)
        d["fields"] = [dict(f, changed=False) for f in d["fields"]]
        d["assessments_diff"] = []
        return d

    monkeypatch.setattr(diff_mod, "course_diff", quiet)
    doc = build.build(_spec(course_codes=("DEMO-01",)))
    section = next(s for s in doc.sections if s.key == "DEMO-01")
    assert len(section.blocks) == 2
    assert section.note


def test_end_to_end_render_prints_both_matrices_in_order(demo_data):
    from app import diff as diff_mod
    from app.reports.render_md import render as render_md
    from app.reports.render_typst import render as render_typst

    real = diff_mod.course_diff

    def changed_coupling(code, a, b):
        d = real(code, a, b)
        d["coupling"] = {
            "goals": {"columns": ["ILO-1", "ILO-2"],
                      "rows": [
                          {"label": "A-1", "status": "unchanged",
                           "cells": {"ILO-1": "coupled", "ILO-2": "added"}},
                          {"label": "A-2", "status": "unchanged",
                           "cells": {"ILO-1": "coupled", "ILO-2": ""}},
                          {"label": "A-9", "status": "removed",
                           "cells": {"ILO-1": "removed", "ILO-2": ""}},
                      ]},
            "assessments": {"columns": ["A-1", "A-2", "A-9"],
                            "rows": [
                                {"label": "Written Exam (Foundations)",
                                 "status": "unchanged",
                                 "cells": {"A-1": "coupled", "A-2": "",
                                           "A-9": ""}},
                                {"label": "New Quiz", "status": "added",
                                 "cells": {"A-1": "added", "A-2": "added",
                                           "A-9": ""}},
                            ]}}
        return d

    original = diff_mod.course_diff
    diff_mod.course_diff = changed_coupling
    try:
        doc = build.build(_spec(course_codes=("DEMO-01",)))
    finally:
        diff_mod.course_diff = original
    section = next(s for s in doc.sections if s.key == "DEMO-01")
    assert [b.title for b in section.blocks] == [
        "Course ILOs × programme ILOs",
        "Assessments × assessed course goals"]
    assert any("A-9" in r.cells[0] and r.change_kind == "removed"
               for r in section.blocks[0].rows)

    md = render_md(doc)
    course_at = md.index("## DEMO-01")
    goals_at = md.index("Course ILOs × programme ILOs")
    assess_at = md.index("Assessments × assessed course goals")
    field_at = md.index("| Field", course_at)
    assert goals_at < assess_at < field_at
    assert "●+" in md and "○" in md and "− A-9" in md

    typ = render_typst(doc)
    goals_at = typ.index("Course ILOs × programme ILOs")
    assess_at = typ.index("Assessments × assessed course goals")
    assert goals_at < assess_at
    assert "●" in typ and "○" in typ and "New Quiz" in typ


