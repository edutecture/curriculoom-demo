from __future__ import annotations

from app.reports.doc import ReportDoc, Row, Section
from app.reports.render_md import MD_EMOJI, render


def _doc() -> ReportDoc:
    return ReportDoc(
        title="Checks — Demo Programme",
        kind="checks",
        meta=(("Snapshot", "20260101T000000Z__programme-1000__demo"),
              ("Excluded rules", "R12, R07")),
        summary_columns=("Course", "fail", "warn"),
        summary_rows=(Row(cells=("DEMO-02", "2", "5")),),
        sections=(
            Section(key="DEMO-02", title="DEMO-02 — Demo Two",
                    columns=("Rule", "Status", "Finding"),
                    rows=(Row(cells=("R06", "fail", "Weights sum to 90%"),
                              status="fail"),
                          Row(cells=("R12", "warn", "Pipe | and\nnewline"),
                              status="warn", acknowledged=True))),
            Section(key="DEMO-GONE", title="DEMO-GONE",
                    note="This course is not present in this snapshot."),
        ),
    )


def test_title_and_meta_are_printed():
    out = render(_doc())
    assert out.startswith("# Checks — Demo Programme")
    assert "20260101T000000Z__programme-1000__demo" in out
    assert "R12, R07" in out


def test_status_becomes_an_emoji_plus_the_word():
    out = render(_doc())
    assert f"{MD_EMOJI['fail']} fail" in out
    assert f"{MD_EMOJI['warn']} warn" in out


def test_pipes_and_newlines_cannot_break_a_table():
    out = render(_doc())
    row = next(line for line in out.splitlines() if "newline" in line)
    assert row.replace("\\|", "").count("|") == 4
    assert "\\|" in row


def test_a_section_with_only_a_note_prints_the_note_and_no_table():
    out = render(_doc())
    tail = out.split("## DEMO-GONE", 1)[1]
    assert "not present in this snapshot" in tail
    assert "|" not in tail


def test_acknowledged_rows_are_visibly_marked():
    out = render(_doc())
    assert "acknowledged" in out.lower()


def test_output_is_deterministic():
    assert render(_doc()) == render(_doc())


def test_every_status_in_the_palette_has_an_emoji():
    from app.validation.engine import STATUSES
    for status in STATUSES:
        assert status in MD_EMOJI


def test_row_ref_is_never_rendered():
    doc = ReportDoc(
        title="Checks",
        kind="checks",
        summary_columns=("Course",),
        summary_rows=(Row(cells=("DEMO-02",), ref="SECRET-OVERRIDES-KEY"),),
        sections=(
            Section(key="DEMO-02", title="DEMO-02",
                    columns=("Rule", "Status", "Finding"),
                    rows=(Row(cells=("R06", "fail", "x"), status="fail",
                              ref="ANOTHER-SECRET-KEY"),)),
        ),
    )
    out = render(doc)
    assert "SECRET-OVERRIDES-KEY" not in out
    assert "ANOTHER-SECRET-KEY" not in out


from app.reports.doc import Block  # noqa: E402


def _matrix_section():
    from app.reports.doc import Row, Section
    block = Block(
        title="Course goals × programme ILOs",
        columns=("Goal", "ILO-1", "ILO-2"),
        rows=(
            Row(cells=("G-1", "coupled", "added"), change_kind="unchanged"),
            Row(cells=("G-2", "removed", ""), change_kind="removed"),
        ),
        note="● = connected in both · + = added in B · ○ = removed in A")
    return Section(key="C", title="Course C", columns=("Field", "A", "B"),
                   rows=(Row(cells=("f", "1", "2"), change_kind="changed"),),
                   blocks=(block,))


def test_matrix_marks_use_plain_table_safe_glyphs():
    from app.reports.doc import ReportDoc
    out = render(ReportDoc(title="t", kind="diff",
                           sections=(_matrix_section(),)))
    assert "| ● | ●+ |" in out
    assert "| ○ |  |" in out
    assert "− G-2" in out
    assert "### Course goals × programme ILOs" in out
    assert "● = connected in both" in out


def test_matrix_blocks_print_before_the_section_table():
    from app.reports.doc import ReportDoc
    out = render(ReportDoc(title="t", kind="diff",
                           sections=(_matrix_section(),)))
    assert out.index("Course goals × programme ILOs") < out.index("| Field")


def test_matrix_labels_are_escaped_like_any_cell():
    from app.reports.doc import ReportDoc, Row, Section
    block = Block(title="M", columns=("Goal", "ILO-1"),
                  rows=(Row(cells=("Go|al", "coupled"),),),
                  note="leg|end")
    section = Section(key="C", title="C", blocks=(block,))
    out = render(ReportDoc(title="t", kind="diff", sections=(section,)))
    assert "Go\\|al" in out and "leg\\|end" in out


def _programme_doc():
    return ReportDoc(
        title="Changes — Demo Programme", kind="diff",
        sections=(Section(key="programme-summary", title="Programme summary",
                          columns=("Course", "Assessments",
                                   "Goal–ILO links", "Fields"),
                          rows=(Row(cells=("DEMO-1", "1+ 1−", "2+", "—"),
                                    change_kind="changed"),
                                Row(cells=("Go|al +", "—", "1−", "3"),
                                    change_kind="added"))),))


def test_programme_summary_prints_counts_and_none_marks_verbatim():
    out = render(_programme_doc())
    assert "| 1+ 1− | 2+ | — |" in out
    assert "| — | 1− | 3 |" in out
    assert "## Programme summary" in out


def test_programme_summary_cells_are_escaped_like_any_cell():
    out = render(_programme_doc())
    row = next(line for line in out.splitlines() if "Go" in line and "+" in line)
    assert "Go\\|al +" in row
    assert row.replace("\\|", "").count("|") == 5


def test_matrix_legend_names_every_mark_the_table_prints():
    from app.reports.build_diff import _MATRIX_LEGEND
    from app.reports.doc import ReportDoc
    from app.reports.render_md import MATRIX_MARKS
    for state, mark in MATRIX_MARKS.items():
        if mark:
            assert f"{mark} = " in _MATRIX_LEGEND, state
    assert "empty = not present" in _MATRIX_LEGEND
    block = Block(title="M", columns=("Goal", "ILO-1", "ILO-2", "ILO-3"),
                  rows=(Row(cells=("G", "coupled", "added", "removed")),
                        Row(cells=("H", "", "", "")),),
                  note=_MATRIX_LEGEND)
    out = render(ReportDoc(title="t", kind="diff",
                           sections=(Section(key="C", title="C",
                                             blocks=(block,)),)))
    assert "| G | ● | ●+ | ○ |" in out
    assert "| H |  |  |  |" in out


def test_a_report_warning_prints_under_the_title():
    doc = ReportDoc(title="Changes — P vs Q", kind="diff",
                    warnings=("These two snapshots are of different "
                              "programmes (P | x in snapshot A).",))
    lines = render(doc).splitlines()
    assert lines[0] == "# Changes — P vs Q"
    assert lines[2].startswith("> **Warning:** These two snapshots")
    assert "P \\| x" in lines[2]
