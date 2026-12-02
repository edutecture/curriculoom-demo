from __future__ import annotations

import pytest

from app.reports.doc import ReportDoc, Row, Section
from app.reports.render_typst import render
from app.reports.typst_text import CHANGE_COLOURS, COLOURS, _typst_str


HOSTILE = 'Course #heading $x$ \\ *bold* _em_ @ref <label> "quoted"'

_CHECKS_COLUMNS = ("Rule", "Status", "Finding", "Detail")


def _doc(title: str = "Checks — Demo", sections: tuple[Section, ...] | None = None,
         with_summary: bool = True) -> ReportDoc:
    if sections is None:
        sections = (
            Section(key="DEMO-02", title=HOSTILE, columns=_CHECKS_COLUMNS,
                    rows=(Row(cells=("R06", "fail", HOSTILE, "detail text"),
                              status="fail"),)),
            Section(key="DEMO-03", title="DEMO-03 — Other course",
                    columns=_CHECKS_COLUMNS, rows=()),
        )
    return ReportDoc(
        title=title, kind="checks",
        meta=(("Snapshot", "20260101T000000Z__programme-1000__demo"),
              ("Programme", "Demo programme")),
        summary_columns=("Course", "fail") if with_summary else (),
        summary_rows=(Row(cells=("DEMO-02", "2")),) if with_summary else (),
        sections=sections,
    )


@pytest.mark.parametrize("ch", ["\\", '"', "#", "$", "*", "_", "@", "<"])
def test_every_dangerous_character_is_escaped(ch):
    out = _typst_str(f"a{ch}b")
    assert out.startswith('"') and out.endswith('"')
    body = out[1:-1]
    assert ch not in body.replace("\\" + ch, "") or ch == "\\"


def test_backslash_is_escaped_first():
    assert _typst_str("a\\#b") == '"a\\\\\\#b"'


def test_hostile_text_cannot_inject_markup():
    out = render(_doc())
    assert "Course #heading" not in out
    assert "Course \\#heading" in out
    assert "<label>" not in out
    assert "\\<label\\>" in out


def test_no_preview_packages_are_imported():
    assert "@preview" not in render(_doc())


def test_page_size_selects_the_typst_paper():
    a3 = render(_doc(), page_size="a3-landscape")
    a4 = render(_doc(), page_size="a4")
    assert 'paper: "a3"' in a3 and "flipped: true" in a3
    assert 'paper: "a4"' in a4 and "flipped: false" in a4


def test_unknown_page_size_is_refused():
    with pytest.raises(ValueError):
        render(_doc(), page_size="poster")


def test_colours_match_the_css_light_theme_tokens():
    assert COLOURS == {"pass": "#16a34a", "fail": "#dc2626", "warn": "#d97706",
                       "manual": "#2563eb", "na": "#6b7280", "error": "#7c3aed"}


def test_no_emoji_in_typst_output():
    out = render(_doc())
    assert not any(e in out for e in "🟥🟧🟦🟩⬜")
    assert "fail" in out


def test_title_block_carries_kind_meta_and_generation_date():
    out = render(_doc())
    assert "CHECKS" in out
    assert 'size: 30pt' in out
    assert "Snapshot" in out and "Programme" in out
    assert "20260101T000000Z\\_\\_programme\\-1000\\_\\_demo" in out
    assert 'datetime.today().display("[year]-[month]-[day]")' in out


def test_the_outline_is_gone():
    assert "#outline(" not in render(_doc())


def test_contents_at_a_glance_only_when_there_is_more_than_one_section():
    assert "Contents at a glance" in render(_doc())
    solo = render(_doc(sections=(Section(key="s", title="Only course",
                                         columns=("Finding",),
                                         rows=(Row(cells=("x",)),)),)))
    assert "Contents at a glance" not in solo


def test_running_footer_carries_title_and_page_counter():
    out = render(_doc())
    assert "footer: context" in out
    assert "counter(page).final()" in out
    footer = out.split("footer: context", 1)[1].split("},", 1)[0]
    assert "Checks — Demo" in footer
    assert "counter(page).display()" in footer


def test_section_headings_are_styled_and_skip_the_cover_title():
    out = render(_doc())
    assert "#show heading.where(level: 1):" in out
    assert "size: 16pt" in out
    assert out.index("#heading(level: 1)") > out.index("size: 30pt")


def test_tables_are_zebra_filled_with_a_strong_accented_header():
    out = render(_doc())
    assert "fill: (col, row) => if calc.odd(row) { zebra }" in out
    assert "table.header(" in out
    assert "#strong[" in out
    assert "stroke: (bottom: 1.1pt + accent)" in out


def test_summary_table_is_large_bold_and_full_width():
    out = render(_doc())
    summary = out.split("#heading(level: 1)[Summary]", 1)[1]
    assert "columns: (1.6fr, 1fr)" in summary
    assert "size: 12.5pt" in summary
    assert "summary_zebra" in summary
    assert "stroke: (bottom: 2.2pt + accent)" in summary
    assert "columns: (1fr, 1fr, 1fr, 1fr, 1fr, 1fr, 1fr)" not in summary


def test_summary_numbers_carry_their_status_colour_and_mute_zeroes():
    doc = ReportDoc(
        title="t", kind="checks",
        summary_columns=("Course", "fail", "pass"),
        summary_rows=(Row(cells=("DEMO-1", "3", "0")),
                      Row(cells=("DEMO-2", "0", "9"))),
        sections=(Section(key="DEMO-1", title="DEMO-1",
                          columns=("Finding",), rows=(Row(cells=("x",)),)),),
    )
    out = render(doc)
    assert '[#text(size: 12.5pt, weight: "bold", fill: rgb("#dc2626"))[3]]' in out
    assert '[#text(size: 12.5pt, fill: rgb("#52525b"))[0]]' in out


def test_diff_summary_state_words_take_the_change_colour():
    doc = ReportDoc(
        title="t", kind="diff",
        summary_columns=("Course", "Changes", "State"),
        summary_rows=(Row(cells=("DEMO-1", "2", "changed"),
                          change_kind="changed"),),
        sections=(Section(key="DEMO-1", title="DEMO-1",
                          columns=("Finding",), rows=(Row(cells=("x",)),)),),
    )
    out = render(doc)
    assert ('[#text(size: 12.5pt, weight: "bold", fill: rgb("#d97706"))'
            '[changed]]') in out


def test_finding_and_detail_columns_take_the_slack():
    out = render(_doc())
    assert "columns: (auto, auto, 1fr, 1fr)" in out
    assert "columns: (1.6fr, 1fr)" in out


@pytest.mark.parametrize("status", sorted(COLOURS))
def test_every_engine_status_prints_its_own_colour(status):
    doc = ReportDoc(
        title="t", kind="checks",
        sections=(Section(key="s", title="S", columns=("Rule", "Status"),
                          rows=(Row(cells=("R06", status), status=status),)),),
    )
    out = render(doc)
    assert f'rgb("{COLOURS[status]}")' in out
    assert f"[{status}]" in out


@pytest.mark.parametrize("change_kind", sorted(CHANGE_COLOURS))
def test_every_change_kind_prints_its_own_colour(change_kind):
    doc = ReportDoc(
        title="t", kind="diff",
        sections=(Section(key="s", title="S", columns=("Status", "Field"),
                          rows=(Row(cells=(change_kind, "f"),
                                    change_kind=change_kind),)),),
    )
    assert f'rgb("{CHANGE_COLOURS[change_kind]}")' in render(doc)


def test_summary_shares_page_1_with_the_cover_and_courses_get_their_own():
    out = render(_doc())
    assert out.count("#pagebreak()") == 2
    summary_at = out.index("#heading(level: 1)[Summary]")
    assert summary_at < out.index("#pagebreak()")
    assert summary_at > out.index("Contents at a glance")


def _diff_doc(old: str, new: str) -> ReportDoc:
    return ReportDoc(
        title="t", kind="diff",
        sections=(Section(key="DEMO-1", title="DEMO-1",
                          columns=("Field", "OLD :: 2025-2026",
                                   "NEW :: 2026-2027"),
                          rows=(Row(cells=("Aim", old, new),
                                    change_kind="changed"),)),),
    )


def test_old_new_pairs_are_marked_word_by_word():
    out = render(_diff_doc("the quick brown fox", "the quick red fox"))
    assert '#box(fill: rgb("#dc2626")' in out
    assert '#box(fill: rgb("#16a34a")' in out
    assert "#strike[brown" in out and "#underline[red" in out
    assert "#strike[quick]" not in out and "#underline[quick]" not in out
    assert "the quick #box(" in out and "]]fox" in out


def test_marks_survive_hostile_cell_values():
    hostile = 'x #heading $a$ <b> "q"'
    out = render(_diff_doc(hostile, "replaced"))
    assert "\\#heading" in out and "\\<b\\>" in out
    assert "#strike[" in out and "#underline[" in out
    assert out.index("#box(fill: rgb(\"#dc2626\")") < out.index("\\#heading")
    assert out.count("#strike[") == 1 and out.count("#underline[") == 1


def test_overlong_values_fall_back_to_unmarked_cells():
    from app.diff import MAX_DIFF_WORDS
    long_old = " ".join(["alpha"] * (MAX_DIFF_WORDS + 1))
    long_new = " ".join(["beta"] * (MAX_DIFF_WORDS + 1))
    out = render(_diff_doc(long_old, long_new))
    assert "#strike[" not in out and "#underline[" not in out
    assert "#box(fill: rgb(" not in out.split("#heading(level: 1)")[1]


def test_checks_sections_never_carry_word_marks():
    out = render(_doc())
    assert "#strike[" not in out and "#underline[" not in out


def test_output_is_deterministic():
    assert render(_doc()) == render(_doc())


def _matrix_doc():
    from app.reports.doc import Block, ReportDoc, Row, Section
    block = Block(
        title="Course goals × programme ILOs",
        columns=("Goal", "ILO-1", "ILO-2"),
        rows=(
            Row(cells=("G-1", "coupled", "added"), change_kind="unchanged"),
            Row(cells=("G-2", "removed", ""), change_kind="removed"),
        ),
        note="● = connected in both · + = added in B · ○ = removed in A")
    section = Section(key="C", title="Course C", columns=("Field", "A", "B"),
                      rows=(Row(cells=("f", "1", "2"),
                                change_kind="changed"),),
                      blocks=(block,))
    return ReportDoc(title="t", kind="diff", sections=(section,))


def test_matrix_cells_carry_their_state_marks():
    out = render(_matrix_doc())
    assert "[●]" in out
    assert f"#text(fill: rgb(\"{CHANGE_COLOURS['added']}\"))[●\\+]" in out
    assert ("#strike[#text(fill: rgb(\""
            f"{CHANGE_COLOURS['removed']}\"))[○]]]") in out
    assert f"#text(fill: rgb(\"{CHANGE_COLOURS['removed']}\"))[G\\-2]" in out


def test_matrix_title_and_legend_are_escaped_content():
    out = render(_matrix_doc())
    assert "#heading(level: 2)[Course goals × programme ILOs]" in out
    legend = next(l for l in out.splitlines() if "connected in both" in l)
    assert legend.startswith("#text(size: 9.5pt, fill: muted)[● ")
    assert "\\+" in legend and "○" in legend and "removed in A" in legend


def test_matrix_cells_survive_hostile_labels():
    from app.reports.doc import Block, ReportDoc, Row, Section
    block = Block(title="M]atrix", columns=("Go]al", "I"),
                  rows=(Row(cells=("a]b", "coupled"),),),
                  note="l]egend")
    section = Section(key="C", title="C", blocks=(block,))
    out = render(ReportDoc(title="t", kind="diff", sections=(section,)))
    assert "a\\]b" in out and "M\\]atrix" in out and "l\\]egend" in out
    assert out.count("]") >= out.count("\\]")


def _programme_doc():
    from app.reports.doc import Row, Section
    return ReportDoc(
        title="Changes — Demo", kind="diff",
        sections=(Section(key="programme-summary", title="Programme summary",
                          columns=("Course", "Assessments",
                                   "Goal–ILO links", "Fields"),
                          rows=(Row(cells=("DEMO-1", "1+ 1−", "2+", "—"),
                                    change_kind="changed"),
                                Row(cells=("DEMO-2", "—", "—", "—"),
                                    change_kind="unchanged"),
                                Row(cells=("BM|3 <", "1+", "—", "3"),
                                    change_kind="added"))),))


def _programme_body(out: str) -> str:
    return out.split("#heading(level: 1)[Programme summary]", 1)[1]


def test_programme_summary_is_full_width_and_accented_like_the_summary():
    out = _programme_body(render(_programme_doc()))
    assert "columns: (1fr, 1fr, 1fr, 1fr)" in out
    assert "stroke: (bottom: 2.2pt + accent)" in out
    assert "summary_zebra" in out


def test_programme_summary_counts_are_coloured_and_none_marks_are_muted():
    out = _programme_body(render(_programme_doc()))
    assert ('#text(size: 12.5pt, weight: "bold", '
            'fill: rgb("#16a34a"))[1+]') in out
    assert ('#text(size: 12.5pt, weight: "bold", '
            'fill: rgb("#dc2626"))[1−]') in out
    assert "fill: muted)[—]" in out
    assert "fill: muted)[DEMO\\-2]" in out


def test_changed_courses_carry_a_whole_row_accent_bar():
    out = _programme_body(render(_programme_doc()))
    assert out.count("table.cell(stroke: (left: 2.4pt + accent))") == 2


def test_programme_summary_cells_survive_hostile_course_names():
    out = _programme_body(render(_programme_doc()))
    assert "BM|3 \\<" in out
    assert "<" not in out.replace("\\<", "")
    assert out.count("[") == out.count("]")


def test_programme_summary_prints_before_any_course_page():
    from app.reports.doc import Row, Section
    doc = ReportDoc(
        title="Changes — Demo", kind="diff",
        summary_columns=("Course", "Changes", "State"),
        summary_rows=(Row(cells=("DEMO-1", "2", "changed")),),
        sections=(
            Section(key="programme-summary", title="Programme summary",
                    columns=("Course", "Fields"),
                    rows=(Row(cells=("DEMO-1", "2")),)),
            Section(key="DEMO-1", title="DEMO-1 — Demo One",
                    columns=("Field", "A", "B"),
                    rows=(Row(cells=("f", "1", "2")),)),
        ))
    out = render(doc)
    assert out.index("#heading(level: 1)[Programme summary]") \
        < out.index("#pagebreak()")


