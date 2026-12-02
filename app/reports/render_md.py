from __future__ import annotations

from app.diff import _md_cell, md_escape
from app.reports.doc import ReportDoc, Row

MD_EMOJI = {
    "fail": "🟥",
    "warn": "🟧",
    "manual": "🟦",
    "pass": "🟩",
    "na": "⬜",
    "error": "🟪",
}

CHANGE_EMOJI = {
    "changed": "🟧",
    "added": "🟩",
    "removed": "🟥",
    "unchanged": "⬜",
}

MATRIX_MARKS = {
    "coupled": "●",
    "assessed": "●",
    "added": "●+",
    "removed": "○",
    "": "",
}
MATRIX_ROW_PREFIX = {"added": "+ ", "removed": "− "}


def _matrix_lines(block) -> list[str]:
    out = [f"### {_md_cell(block.title)}", "",
           "| " + " | ".join(_md_cell(c) for c in block.columns) + " |",
           "|" + "|".join(["---"] * len(block.columns)) + "|"]
    for r in block.rows:
        cells = [_md_cell(MATRIX_ROW_PREFIX.get(r.change_kind, "") + r.cells[0])]
        cells += [MATRIX_MARKS[c] if c in MATRIX_MARKS else _md_cell(c)
                  for c in r.cells[1:]]
        out.append("| " + " | ".join(cells) + " |")
    if block.note:
        out += ["", md_escape(block.note)]
    out.append("")
    return out


def _status_cell(row: Row) -> str:
    if row.status:
        return f"{MD_EMOJI.get(row.status, '')} {row.status}".strip()
    if row.change_kind:
        return f"{CHANGE_EMOJI.get(row.change_kind, '')} {row.change_kind}".strip()
    return ""


def _table(columns: tuple[str, ...], rows: tuple[Row, ...],
           status_col: int = -1, change_col: bool = False) -> list[str]:
    change_col = change_col and status_col == -1 and any(r.change_kind for r in rows)
    if change_col:
        columns = columns + ("Change",)
    out = ["| " + " | ".join(_md_cell(c) for c in columns) + " |",
           "|" + "|".join(["---"] * len(columns)) + "|"]
    for row in rows:
        cells = []
        sep = "; " if row.listed else " "
        for i, cell in enumerate(row.cells):
            cells.append(_status_cell(row) if i == status_col
                         else _md_cell(cell, line_sep=sep))
        if row.acknowledged:
            why = f": {_md_cell(row.ack_note)}" if row.ack_note else ""
            cells[-1] = (cells[-1] + f" _(acknowledged{why})_").strip()
        if change_col:
            cells.append(_status_cell(row))
        out.append("| " + " | ".join(cells) + " |")
    return out


def _status_column(columns: tuple[str, ...]) -> int:
    for i, name in enumerate(columns):
        if name.lower() == "status" or name.lower() == "state":
            return i
    return -1


def render(doc: ReportDoc) -> str:
    lines = [f"# {_md_cell(doc.title)}", ""]
    for warning in doc.warnings:
        lines += [f"> **Warning:** {md_escape(warning, line_start=False)}", ""]
    if doc.meta:
        lines.append("_" + " · ".join(f"{_md_cell(k)}: {_md_cell(v)}"
                                      for k, v in doc.meta if v) + "_")
        lines.append("")
    if doc.summary_rows:
        lines += _table(doc.summary_columns, doc.summary_rows,
                        _status_column(doc.summary_columns))
        lines.append("")
    for section in doc.sections:
        lines.append(f"## {_md_cell(section.title)}")
        if section.subtitle:
            lines += ["", f"_{_md_cell(section.subtitle)}_"]
        lines.append("")
        for block in section.blocks:
            lines += _matrix_lines(block)
        if section.note:
            lines += [md_escape(section.note), ""]
            continue
        lines += _table(section.columns, section.rows,
                        _status_column(section.columns),
                        change_col=(doc.kind == "diff"
                                    and section.key != "programme-summary"))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
