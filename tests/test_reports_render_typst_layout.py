from __future__ import annotations

import pytest
from test_reports_render_typst import _programme_body, _programme_doc

from app.reports.doc import ReportDoc, Row, Section
from app.reports.render_typst import render
from app.reports.typst_text import COLOURS, escape_markup


ZWSP = "\u200b"
URL = "https://video.example.org/watch?v=" + "a" * 120


def _one_table(columns, cells, **row_kw) -> ReportDoc:
    return ReportDoc(
        title="t", kind="checks",
        sections=(Section(key="k", title="K", columns=columns,
                          rows=(Row(cells=cells, **row_kw),)),))


@pytest.mark.parametrize("ch", ["\\", '"', "#", "$", "*", "_", "@", "<", ">",
                                "`", "[", "]", "/", "=", "+", "-", "~", "'"])
def test_escape_markup_escapes_every_probed_character_once(ch):
    assert escape_markup(f"a{ch}b") == f"a\\{ch}b"


def test_a_note_only_section_prints_the_note_without_brackets():
    note = "No field changed between these two snapshots."
    doc = ReportDoc(title="t", kind="diff",
                    sections=(Section(key="k", title="K", note=note),))
    out = render(doc)
    assert "\n" + escape_markup(note) + "\n" in out
    assert "[" + escape_markup(note) + "]" not in out
    assert "#table(" not in out


def test_a_long_unbreakable_run_gets_break_opportunities():
    out = escape_markup(URL, max_run=20)
    assert ZWSP in out
    assert max(len(r.replace("\\", "")) for r in out.split(ZWSP)) <= 20
    assert out.replace(ZWSP, "").replace("\\", "") == URL


def test_a_short_run_is_left_alone():
    assert ZWSP not in escape_markup("DEMO-03 - Change Management Basics", 20)


def test_nothing_is_broken_unless_a_caller_asks_for_it():
    assert ZWSP not in escape_markup(URL)


def test_the_cover_identity_strings_stay_searchable():
    snapshot = "20260921T053206Z__programme-1234"
    doc = ReportDoc(title="Checks — " + snapshot, kind="checks",
                    meta=(("Snapshot", snapshot),
                          ("Snapshot taken", "2026-09-21T05:32:06+00:00")),
                    sections=(Section(key=snapshot, title=snapshot),))
    out = render(doc, page_size="a4")
    assert ZWSP not in out
    assert out.count(escape_markup(snapshot)) >= 3


def test_a_table_cell_still_breaks_its_long_runs():
    out = render(_one_table(("Rule", "Detail"), ("R04", URL)))
    assert ZWSP in out
    assert out.replace(ZWSP, "").replace("\\", "").count(URL) == 1


def test_a_diff_cell_pair_breaks_long_runs_too():
    long_old, long_new = "a" * 150, "b" * 150
    doc = ReportDoc(
        title="t", kind="diff",
        sections=(Section(key="k", title="K",
                          columns=("Field", "OLD :: A", "NEW :: B"),
                          rows=(Row(cells=("f", long_old, long_new),
                                    change_kind="changed"),)),))
    out = render(doc)
    assert long_old not in out and long_new not in out
    assert out.replace(ZWSP, "").replace("\\", "").count(long_old) >= 1


def test_the_chunk_is_sized_to_the_table_not_to_a_worst_case():
    field = "individual_weight_total"
    doc = _one_table(("Rule", "Status", "Finding", "Detail"),
                     ("R06", "fail", field, "x" * 200), status="fail")
    assert escape_markup(field) in render(doc)


def test_an_ellipsis_is_not_substituted_for_three_dots():
    assert escape_markup("wait for it... really") == "wait for it\\.\\.\\. really"
    assert escape_markup("end.") == "end."


def test_a_leading_number_is_not_an_enumeration_item():
    assert escape_markup("1. First") == "1\\. First"
    assert escape_markup("v1.2 of the rubric") == "v1.2 of the rubric"


def test_newlines_never_break_the_line_oriented_template():
    assert "\n" not in escape_markup("a\nb\r\nc")


def test_an_empty_section_title_still_names_its_heading():
    doc = ReportDoc(title="t", kind="checks",
                    sections=(Section(key="DEMO-1", title=""),))
    out = render(doc)
    assert "#heading(level: 1)[DEMO\\-1]" in out
    assert "#heading(level: 1)[]" not in out


def test_an_unknown_status_does_not_borrow_the_na_grey():
    out = render(_one_table(("Rule", "Status"), ("R05", "?"), status="fnord"))
    assert f'rgb("{COLOURS["na"]}")' not in out
    assert "fnord" in out


def test_every_prose_column_shares_the_slack():
    out = render(_one_table(("Rule", "Status", "Finding", "Detail"),
                            ("R07", "warn", "S" * 300, "D" * 9000),
                            status="warn"))
    assert "columns: (auto, auto, 1fr, 1fr)," in out
    out = render(_one_table(("Rule", "Status", "Note"),
                            ("R07", "warn", "N" * 300), status="warn"))
    assert "columns: (auto, auto, 1fr)," in out


def test_short_unnamed_columns_stay_auto():
    out = render(_one_table(("Rule", "Count"), ("R07", "3")))
    assert "columns: (auto, auto)," in out


def _wide_matrix(ncols: int, head, label="Demo assignment"):
    from app.reports.doc import Block
    columns = ("Assessment",) + tuple(head(i) for i in range(1, ncols + 1))
    return Block(title=f"M{ncols}", columns=columns,
                 rows=(Row(cells=(label,) + ("assessed",) * ncols),
                       Row(cells=("Exam",) + ("added",) * ncols,
                           change_kind="added")),
                 note="legend")


def _matrix_only(block, page_size: str) -> str:
    section = Section(key="C", title="C", blocks=(block,))
    return render(ReportDoc(title="t", kind="diff", sections=(section,)),
                  page_size=page_size)


def test_the_cover_meta_sits_under_the_title_and_its_values_wrap():
    doc = ReportDoc(title="Changes — Demo", kind="diff",
                    meta=(("Side order", "SWAPPED — " + "long note " * 30),),
                    sections=(Section(key="k", title="K"),))
    out = render(doc, page_size="a4")
    cover = out.split("#line(length: 100%, stroke: 1pt + accent)", 1)[0]
    assert "gutter: 12mm" not in cover
    assert "columns: (auto, 1fr)," in cover
    assert cover.index("size: 30pt") < cover.index("columns: (auto, 1fr),")


def test_a_very_long_cover_value_gets_break_opportunities():
    snapshot = "20261123T234637Z__programme-2000__" + "x" * 90
    doc = ReportDoc(title="t", kind="diff", meta=(("Snapshot A", snapshot),),
                    sections=(Section(key="k", title="K"),))
    out = render(doc, page_size="a4")
    assert ZWSP in out
    assert out.replace(ZWSP, "").count(escape_markup(snapshot)) == 1


def test_a_matrix_that_fits_keeps_upright_headers():
    out = _matrix_only(_wide_matrix(3, lambda i: f"ILO-{i}"), "a4")
    assert "#rotate(" not in out
    assert "auto, auto, auto)," in out


def test_a_wide_matrix_turns_its_headers_and_fixes_its_column_widths():
    out = _matrix_only(_wide_matrix(14, lambda i: f"DEMOCODE-{i}"), "a4")
    assert out.count("#rotate(-90deg, reflow: true)") == 14
    assert "auto" not in out.split("#heading(level: 2)", 1)[1].split("#table(", 1)[1].split("\n", 2)[1]
    assert "#rotate(" not in _matrix_only(
        _wide_matrix(14, lambda i: f"DEMOCODE-{i}"), "a2-landscape")


def test_a_matrix_wider_than_the_page_is_printed_in_parts_and_loses_nothing():
    out = _matrix_only(_wide_matrix(70, lambda i: f"G-{i}"), "a4")
    assert "Columns 1 to " in out and " of 70]" in out
    assert out.count("#table(") > 1
    for i in range(1, 71):
        assert out.count(f"#strong[G\\-{i}]]") == 1
    assert out.count("[Demo assignment]") == out.count("#table(")


def test_long_matrix_headers_become_numbers_with_a_key():
    head = lambda i: f"Understand and apply theory number {i} in practice"
    out = _matrix_only(_wide_matrix(9, head), "a4")
    assert "#rotate(" not in out
    for i in range(1, 10):
        assert f"#strong[{i}] {escape_markup(head(i))}" in out


def _overlaps(pdf) -> list[str]:
    import html
    import re
    import subprocess
    text = subprocess.run(["pdftotext", "-bbox", str(pdf), "-"],
                          capture_output=True, text=True, check=True).stdout
    hits = []
    for number, page in enumerate(text.split("<page ")[1:], 1):
        width, height = map(float, re.search(
            r'width="([\d.]+)" height="([\d.]+)"', page).groups())
        words = [(float(a), float(b), float(c), float(d), html.unescape(t))
                 for a, b, c, d, t in re.findall(
                     r'<word xMin="([-\d.]+)" yMin="([-\d.]+)" '
                     r'xMax="([-\d.]+)" yMax="([-\d.]+)">(.*?)</word>', page)]
        for i, (a, b, c, d, t) in enumerate(words):
            if a < 0 or b < 0 or c > width + 0.5 or d > height + 0.5:
                hits.append(f"p{number} off the page: {t!r}")
            for a2, b2, c2, d2, t2 in words[i + 1:]:
                ix = min(c, c2) - max(a, a2)
                iy = min(d, d2) - max(b, b2)
                if (ix > 1.0 and iy > 0.25 * min(d - b, d2 - b2)
                        and ix * iy > 0.15 * min((c - a) * (d - b),
                                                 (c2 - a2) * (d2 - b2))):
                    hits.append(f"p{number} overlap: {t!r} / {t2!r}")
    return hits


@pytest.mark.parametrize("page_size", ["a4", "a4-landscape", "a3",
                                       "a3-landscape", "a2", "a2-landscape"])
def test_no_word_is_printed_over_another_on_any_paper(page_size, tmp_path):
    import shutil
    from app.reports import compile as rcompile
    if not rcompile.typst_available() or shutil.which("pdftotext") is None:
        pytest.skip("needs typst and pdftotext")
    long_label = "Written examination with open and closed questions " * 2
    long_head = lambda i: f"Understand and critically apply theory {i} in practice"
    section = Section(
        key="C", title="Course C — " + "a very long course title " * 6,
        columns=("Field", "OLD :: 2025-2026", "NEW :: 2026-2027"),
        rows=(Row(cells=("A" * 80, "https://example.org/" + "a" * 300, "b"),
                  change_kind="changed"),
              Row(cells=("Teaching staff", "x " * 200, "y " * 200),
                  change_kind="changed")),
        blocks=(_wide_matrix(4, lambda i: f"ILO-{i}"),
                _wide_matrix(14, lambda i: f"DEMOCODEWW-{i}"),
                _wide_matrix(70, lambda i: f"MWMW-{i}", long_label),
                _wide_matrix(45, long_head, long_label)))
    doc = ReportDoc(
        title="Changes — " + "Bachelor in Demo Sciences and Other Things " * 3,
        kind="diff",
        meta=(("Side order", "SWAPPED — " + "long note " * 40),
              ("Snapshot A", "20261123T234637Z__programme-2000__" + "x" * 90),
              ("Scope A", "semester 1 only " * 12)),
        sections=(section,),
        summary_columns=("Course", "fail", "warn", "manual", "pass", "na", "error"),
        summary_rows=(Row(cells=("LONGCOURSECODE" * 4, "1", "2", "0", "5", "5", "0")),
                      Row(cells=("programme", "0", "0", "0", "1", "0", "0"))))
    typ = tmp_path / "report.typ"
    typ.write_text(render(doc, page_size=page_size), encoding="utf-8")
    assert _overlaps(rcompile.compile_pdf(typ)) == []


def test_programme_summary_course_code_sits_in_one_content_block():
    out = _programme_body(render(_programme_doc()))
    assert ('table.cell(stroke: (left: 2.4pt + accent))'
            '[#text(size: 12.5pt, weight: "bold"') in out
    assert "[[#text" not in out


@pytest.mark.parametrize("ch", ["‎", "‏", "‪", "‫",
                                "‬", "‭", "‮", "⁦",
                                "⁧", "⁨", "⁩"])
def test_escape_markup_drops_bidirectional_controls(ch):
    assert escape_markup(f"{ch}RTL{ch} x") == "RTL x"


def test_a_bidirectional_override_in_stored_text_still_compiles(tmp_path):
    from app.reports import compile as rcompile
    if not rcompile.typst_available():
        pytest.skip("needs typst")
    evil = "‮RTL"
    doc = ReportDoc(title=evil, kind="diff",
                    meta=(("Programme", evil),),
                    sections=(Section(key=evil, title=evil,
                                      columns=("Field", "A", "B"),
                                      rows=(Row(cells=(evil, evil, "b"),
                                                change_kind="changed"),)),
                              Section(key="n", title="n", note=evil)))
    typ = tmp_path / "bidi.typ"
    typ.write_text(render(doc), encoding="utf-8")
    assert rcompile.compile_pdf(typ).exists()


def test_a_report_warning_is_boxed_under_the_title():
    doc = ReportDoc(title="Changes — P vs Q", kind="diff",
                    meta=(("Programme A", "P"),),
                    warnings=("Different programmes [P] and #Q.",))
    out = render(doc)
    warning = next(l for l in out.splitlines() if "WARNING" in l)
    assert warning.startswith("#block(width: 100%, stroke: 1.6pt + "
                              f'rgb("{COLOURS["fail"]}")')
    assert "Different programmes \\[P\\] and \\#Q." in warning
    assert out.index("Changes — P vs Q]]") < out.index("WARNING") \
        < out.index("#grid(")


def test_the_matrix_legend_names_the_marks_the_pdf_prints():
    from app.reports.build_diff import _MATRIX_LEGEND
    from app.reports.typst_tables import _matrix_cell
    assert "●+ = added in B" in _MATRIX_LEGEND
    assert "[●\\+]" in _matrix_cell("added")
    assert _matrix_cell("") == "[ ]" and "empty = not present" in _MATRIX_LEGEND
