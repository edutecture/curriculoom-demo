from __future__ import annotations

from app.reports.doc import ReportDoc
from app.reports.typst_tables import _META_RUN_A4, _matrix_lines, _programme_table, _rgb, _table
from app.reports.typst_text import (
    COLOURS, PAPERS, _ACCENT, _FRAME_MM, _INK, _MUTED, _ZEBRA, _ZEBRA_SUMMARY, _content,
    _escape, escape_markup,
)


def render(doc: ReportDoc, page_size: str = "a3-landscape") -> str:
    if page_size not in PAPERS:
        raise ValueError(f"unknown page size: {page_size!r}")
    paper, flipped = PAPERS[page_size]

    lines = [
        f"#let accent = {_rgb(_ACCENT)}",
        f"#let ink = {_rgb(_INK)}",
        f"#let muted = {_rgb(_MUTED)}",
        f"#let zebra = {_rgb(_ZEBRA)}",
        f"#let summary_zebra = {_rgb(_ZEBRA_SUMMARY)}",
        "",
        "#show heading.where(level: 1): it => block(above: 7mm, below: 4mm)[",
        '  #text(size: 16pt, weight: "bold", fill: ink)[#it.body]',
        "  #v(2mm)",
        "  #line(length: 100%, stroke: 0.8pt + accent)",
        "]",
        "",
        "#set page(",
        f'  paper: "{paper}",',
        f'  flipped: {"true" if flipped else "false"},',
        "  margin: (top: 18mm, bottom: 16mm, x: 14mm),",
        "  footer: context {",
        "    set text(size: 9pt, fill: muted)",
        "    let total = counter(page).final().first()",
        "    grid(",
        "      columns: (1fr, auto),",
        "      align: (left, right),",
        f"      [{_escape(doc.title)}],",
        "      [Page #counter(page).display() of #total],",
        "    )",
        "  },",
        ")",
        "#set text(size: 12pt)",
        "#set par(justify: false)",
        "",
        f"#block[#text(size: 10.5pt, weight: \"bold\", fill: accent, "
        f"tracking: 1.4pt)[{_escape(doc.kind.upper())}]]",
        "#v(2.5mm)",
        f'#block[#text(size: 30pt, weight: "bold", fill: ink)[{_escape(doc.title)}]]',
        "#v(4mm)",
    ]
    for warning in doc.warnings:
        lines += [
            f"#block(width: 100%, stroke: 1.6pt + {_rgb(COLOURS['fail'])}, "
            "inset: 8pt, radius: 3pt)"
            f'[#text(weight: "bold", fill: {_rgb(COLOURS["fail"])})[WARNING] '
            f"{escape_markup(warning)}]",
            "#v(3mm)",
        ]
    lines += [
        "#grid(",
        "    columns: (auto, 1fr),",
        "    column-gutter: 10pt,",
        "    row-gutter: 7pt,",
        "    align: (right, left),",
    ]
    meta_cells: list[str] = []
    meta_run = int(_META_RUN_A4 * _FRAME_MM[page_size] / _FRAME_MM["a4"])
    for label, value in doc.meta:
        if not value:
            continue
        meta_cells += [f"text(fill: muted)[{_escape(label)}]",
                       _content(value, meta_run)]
    meta_cells += [
        "text(fill: muted)[Generated]",
        'datetime.today().display("[year]-[month]-[day]")',
    ]
    for cell in meta_cells:
        lines.append(f"    {cell},")
    lines += [
        ")",
        "#v(3mm)",
        "#line(length: 100%, stroke: 1pt + accent)",
        "#v(5mm)",
    ]

    if len(doc.sections) > 1:
        lines += [
            "#block(below: 4mm)[",
            '  #text(size: 12pt, weight: "bold", fill: accent)'
            "[Contents at a glance]",
            "  #v(2mm)",
            "  #grid(",
            "    columns: (1fr, 1fr, 1fr),",
            "    gutter: 8pt,",
        ]
        for section in doc.sections:
            lines.append(f"    text(size: 10.5pt){_content(section.title or section.key or '(untitled)')},")
        lines += [
            "  )",
            "]",
        ]
    if doc.summary_rows:
        lines.append("#heading(level: 1)[Summary]")
        lines += _table(doc.summary_columns, doc.summary_rows, summary=True,
                        page_size=page_size)

    programme = next(
        (s for s in doc.sections if s.key == "programme-summary"), None)
    if programme is not None:
        lines.append("#heading(level: 1)[Programme summary]")
        lines += _programme_table(programme, page_size)

    for i, section in enumerate(doc.sections):
        if section.key == "programme-summary":
            continue
        lines.append("#pagebreak()")
        title = section.title or section.key or "(untitled)"
        lines.append(f"#heading(level: 1){_content(title)}")
        if section.subtitle:
            lines.append(
                f"#text(fill: muted)[#emph[{_escape(section.subtitle)}]]")
        for block in section.blocks:
            lines += _matrix_lines(block, page_size)
        if section.note:
            lines.append("#v(1mm)")
            lines.append(escape_markup(section.note))
        elif section.columns:
            lines += _table(section.columns, section.rows,
                            page_size=page_size)
    return "\n".join(lines) + "\n"
