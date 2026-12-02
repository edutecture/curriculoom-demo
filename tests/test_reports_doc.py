from __future__ import annotations

import dataclasses

import pytest

from app.reports.doc import ReportDoc, Row, Section, iter_cells

FORMATTING = "🟥🟧🟦🟩⬜"


def _doc() -> ReportDoc:
    return ReportDoc(
        title="Checks — Demo",
        kind="checks",
        meta=(("Snapshot", "20260101T000000Z__programme-1000__demo"),
              ("Excluded rules", "R12, R07")),
        summary_columns=("Course", "fail", "warn"),
        summary_rows=(Row(cells=("DEMO-02", "2", "5")),),
        sections=(Section(key="DEMO-02", title="DEMO-02 — Demo Two",
                          columns=("Rule", "Status", "Detail"),
                          rows=(Row(cells=("R12", "warn", "goal not assessed"),
                                    status="warn"),)),),
    )


def test_nodes_are_frozen():
    row = Row(cells=("a",))
    with pytest.raises(dataclasses.FrozenInstanceError):
        row.status = "fail"   # type: ignore[misc]


def test_iter_cells_visits_meta_summary_and_section_cells():
    cells = list(iter_cells(_doc()))
    assert "DEMO-02" in cells
    assert "goal not assessed" in cells
    assert "R12, R07" in cells
    assert "Checks — Demo" in cells


def test_the_tree_carries_no_formatting_characters():
    for cell in iter_cells(_doc()):
        assert not any(ch in cell for ch in FORMATTING), cell


def test_status_is_a_field_not_a_glyph():
    row = _doc().sections[0].rows[0]
    assert row.status == "warn"
    assert "warn" in row.cells
