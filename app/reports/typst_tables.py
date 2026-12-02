from __future__ import annotations

from app.diff import word_diff
from app.reports.doc import Row
from app.reports.typst_text import (
    CHANGE_COLOURS, COLOURS, _CELL_PAD_MM, _DEL_FILL, _FRAME_MM, _INK, _INS_FILL, _MINUS_MARK,
    _MIN_RUN, _MUTED, _NONE_MARK, _NO_BREAKS, _PLUS_MARK, _RUN_CHAR_MM, _UNKNOWN_COLOUR,
    _WIDE_COLUMN, _WIDE_COLUMNS, _content, _escape, _run_limit, escape_markup,
)


def _rgb(hex_colour: str) -> str:
    return f'rgb("{hex_colour}")'


def _swatch(colour: str, label: str) -> str:
    return (f'[#box(fill: {_rgb(colour)}, radius: 2.5pt, '
            f'inset: (x: 4pt, y: 1.5pt))'
            f'#text(fill: white, size: 9pt, weight: "bold")[{_escape(label)}]]')


def _cell(row: Row, index: int, status_col: int,
          max_run: int = _NO_BREAKS) -> str:
    if index == status_col and row.status:
        return _swatch(COLOURS.get(row.status, _UNKNOWN_COLOUR), row.status)
    if index == status_col and row.change_kind:
        return _swatch(
            CHANGE_COLOURS.get(row.change_kind, _UNKNOWN_COLOUR),
            row.change_kind)
    text = row.cells[index]
    if row.acknowledged and index == len(row.cells) - 1:
        text = (f"{text} (acknowledged: {row.ack_note})" if row.ack_note
                else f"{text} (acknowledged)")
    return _content(text, max_run)


def _status_column(columns: tuple[str, ...]) -> int:
    for i, name in enumerate(columns):
        if name.lower() in ("status", "state"):
            return i
    return -1


def _diff_side_columns(columns: tuple[str, ...]) -> tuple[int, int]:
    old_col = next((i for i, c in enumerate(columns)
                    if c.startswith("OLD ::")), -1)
    new_col = next((i for i, c in enumerate(columns)
                    if c.startswith("NEW ::")), -1)
    return old_col, new_col


def _marked_cell(tokens: list[dict], mark: str,
                 max_run: int = _NO_BREAKS) -> str:
    parts: list[str] = []
    for token in tokens:
        body = escape_markup(token["text"], max_run)
        if token["op"] == mark:
            fill = _DEL_FILL if mark == "del" else _INS_FILL
            effect = "#strike" if mark == "del" else "#underline"
            parts.append(f'#box(fill: {_rgb(fill)}, radius: 2pt, '
                         f'inset: (x: 2pt, y: 0pt))'
                         f'[#text(fill: white)[{effect}[{body}]]]')
        else:
            parts.append(body)
    return "[" + "".join(parts) + "]"


def _diff_cells(row: Row, old_col: int, new_col: int,
                max_run: int = _NO_BREAKS) -> tuple[str, str]:
    marked = word_diff(row.cells[old_col], row.cells[new_col])
    if marked["truncated"]:
        return (_content(row.cells[old_col], max_run),
                _content(row.cells[new_col], max_run))
    return (_marked_cell(marked["old"], "del", max_run),
            _marked_cell(marked["new"], "ins", max_run))


def _column_widths(columns: tuple[str, ...],
                   rows: tuple[Row, ...] = ()) -> list[str]:
    widths = []
    for i, name in enumerate(columns):
        longest = max([len(name)] + [len(row.cells[i]) for row in rows
                                     if i < len(row.cells)])
        wide = (name.strip().lower() in _WIDE_COLUMNS
                or longest > _WIDE_COLUMN)
        widths.append("1fr" if wide else "auto")
    return widths


def _summary_cell(columns: tuple[str, ...], index: int, row: Row,
                  max_run: int = _NO_BREAKS) -> str:
    name = columns[index].strip().lower()
    text = row.cells[index]
    if name in COLOURS and text != "0":
        fill, weight = COLOURS[name], 'weight: "bold", '
    elif name in CHANGE_COLOURS or name == "state":
        fill = CHANGE_COLOURS.get(row.change_kind, CHANGE_COLOURS["unchanged"])
        weight = 'weight: "bold", '
    elif name == "changes" and text != "0":
        fill, weight = _INK, 'weight: "bold", '
    elif text == "0":
        fill, weight = _MUTED, ""
    else:
        fill, weight = _INK, 'weight: "bold", '
    return (f"[#text(size: 12.5pt, {weight}fill: {_rgb(fill)})"
            f"[{escape_markup(text, max_run)}]]")


def _table(columns: tuple[str, ...], rows: tuple[Row, ...],
           *, summary: bool = False,
           page_size: str = "a3-landscape") -> list[str]:
    status_col = _status_column(columns)
    old_col, new_col = (0, 0) if summary else _diff_side_columns(columns)
    widths = (["1.6fr"] + ["1fr"] * (len(columns) - 1) if summary
              else _column_widths(columns, rows))
    longest = tuple(
        max([len(name)] + [len(row.cells[i]) for row in rows
                           if i < len(row.cells)])
        for i, name in enumerate(columns))
    max_run = _run_limit(widths, page_size, longest)
    if summary:
        frame = _FRAME_MM.get(page_size, _FRAME_MM["a4"])
        first_mm = frame * 1.6 / (len(columns) + 0.6) - _CELL_PAD_MM
        max_run = max(_MIN_RUN, int(first_mm / _RUN_CHAR_MM))
    out = ["#table(",
           f"  columns: ({', '.join(widths)}),",
           "  stroke: none,",
           "  inset: (x: 6pt, y: 6pt)," if summary
           else "  inset: (x: 6pt, y: 4.5pt),",
           f"  fill: (col, row) => if calc.odd(row) {{ "
           f"{'summary_zebra' if summary else 'zebra'} }},",
           "  table.header("]
    for c in columns:
        stroke = "2.2pt" if summary else "1.1pt"
        size = "10pt"
        out.append(f"    table.cell(fill: ink, "
                   f"stroke: (bottom: {stroke} + accent))"
                   f"[#text(fill: white, size: {size})"
                   f"[#strong[{_escape(c)}]]],")
    out.append("  ),")
    for row in rows:
        if not summary and old_col >= 0 and new_col >= 0 and row.change_kind:
            marked_old, marked_new = _diff_cells(row, old_col, new_col, max_run)
            cells = ", ".join(
                marked_old if i == old_col
                else marked_new if i == new_col
                else _cell(row, i, status_col, max_run)
                for i in range(len(row.cells)))
        elif summary:
            cells = ", ".join(
                _summary_cell(columns, i, row, max_run if i == 0 else _NO_BREAKS)
                for i in range(len(row.cells)))
        else:
            cells = ", ".join(_cell(row, i, status_col, max_run)
                              for i in range(len(row.cells)))
        out.append(f"  {cells},")
    out.append(")")
    return out


def _programme_count_cell(text: str) -> str:
    if text == _NONE_MARK:
        return f"[#text(size: 12.5pt, fill: muted)[{_escape(text)}]]"
    parts: list[str] = []
    for token in text.split(" "):
        if token.endswith(_PLUS_MARK):
            fill = CHANGE_COLOURS["added"]
        elif token.endswith(_MINUS_MARK):
            fill = CHANGE_COLOURS["removed"]
        else:
            fill = _INK
        parts.append(f'#text(size: 12.5pt, weight: "bold", '
                     f'fill: {_rgb(fill)})[{token}]')
    return "[" + " ".join(parts) + "]"


def _programme_course_cell(text: str, change_kind: str,
                           max_run: int = _NO_BREAKS) -> str:
    if change_kind == "unchanged":
        return (f"[#text(size: 12.5pt, fill: muted)"
                f"[{escape_markup(text, max_run)}]]")
    return (f'[#text(size: 12.5pt, weight: "bold", '
            f'fill: {_rgb(_INK)})[{escape_markup(text, max_run)}]]')


def _programme_table(section, page_size: str = "a3-landscape") -> list[str]:
    columns = section.columns
    max_run = _run_limit(["1fr"] * len(columns), page_size)
    out = ["#table(",
           f"  columns: ({', '.join(['1fr'] * len(columns))}),",
           "  stroke: none,",
           "  inset: (x: 6pt, y: 6pt),",
           "  fill: (col, row) => if calc.odd(row) { summary_zebra },",
           "  table.header("]
    for c in columns:
        out.append(f"    table.cell(fill: ink, "
                   f"stroke: (bottom: 2.2pt + accent))"
                   f"[#text(fill: white, size: 10pt)"
                   f"[#strong[{_escape(c)}]]],")
    out.append("  ),")
    for row in section.rows:
        accent = row.change_kind not in ("", "unchanged")
        cells = []
        for i, text in enumerate(row.cells):
            body = (_programme_course_cell(text, row.change_kind, max_run)
                    if i == 0 else _programme_count_cell(text))
            if i == 0 and accent:
                body = f"table.cell(stroke: (left: 2.4pt + accent)){body}"
            cells.append(body)
        out.append("  " + ", ".join(cells) + ",")
    out.append(")")
    return out


_HEAD_CHAR_MM = 3.0
_LABEL_CHAR_MM = 2.9
_WIDEST_CHAR_MM = 4.2
_TURNED_COL_MM = 7.5
_NUMBERED_COL_MM = 9.5
_TURNED_CHAR_MM = 2.6
_TURNED_MAX_CHARS = 22
_LABEL_MIN_MM = 25
_META_RUN_A4 = 60
_LABEL_MAX_SHARE = 0.35


def _matrix_cell(state: str) -> str:
    if state in ("coupled", "assessed"):
        return f"[{_escape('●')}]"
    if state == "added":
        return (f"[#text(fill: {_rgb(CHANGE_COLOURS['added'])})"
                f"[{_escape('●+')}]]")
    if state == "removed":
        return (f"[#strike[#text(fill: {_rgb(CHANGE_COLOURS['removed'])})"
                f"[{_escape('○')}]]]")
    return "[ ]"


def _matrix_header_cell(body: str) -> str:
    return (f"    table.cell(fill: ink, stroke: (bottom: 1.1pt + accent))"
            f"[{body}],")


def _matrix_head_text(text: str) -> str:
    return f"#text(fill: white, size: 10pt)[#strong[{_escape(text)}]]"


def _matrix_row(row: Row, columns: list[int], max_run: int = _NO_BREAKS) -> str:
    label = escape_markup(row.cells[0], max_run)
    if row.change_kind in CHANGE_COLOURS and row.change_kind != "unchanged":
        label = (f"#text(fill: "
                 f"{_rgb(CHANGE_COLOURS[row.change_kind])})[{label}]")
    cells = [f"[{label}]"] + [_matrix_cell(row.cells[i]) for i in columns]
    return f"  {', '.join(cells)},"


def _matrix_label_width(block, frame_mm: float) -> tuple[float, int]:
    longest = max([len(block.columns[0])] + [len(r.cells[0]) for r in block.rows])
    width = round(min(
        max(longest * _LABEL_CHAR_MM + _CELL_PAD_MM, _LABEL_MIN_MM),
        frame_mm * _LABEL_MAX_SHARE), 1)
    return width, max(4, int((width - _CELL_PAD_MM) / _WIDEST_CHAR_MM))


def _matrix_fits_upright(block, frame_mm: float, label_mm: float) -> bool:
    width = label_mm
    for name in block.columns[1:]:
        width += max(len(name), 1) * _HEAD_CHAR_MM + _CELL_PAD_MM
    return width <= frame_mm


def _matrix_lines(block, page_size: str = "a3-landscape") -> list[str]:
    frame_mm = _FRAME_MM.get(page_size, _FRAME_MM["a4"])
    out = [f"#heading(level: 2){_content(block.title)}", "#v(1mm)"]
    data = list(range(1, len(block.columns)))

    label_mm, label_run = _matrix_label_width(block, frame_mm)
    label_head = ("#text(fill: white, size: 10pt)[#strong["
                  + escape_markup(block.columns[0], label_run) + "]]")

    if _matrix_fits_upright(block, frame_mm, label_mm):
        widths = ", ".join([f"{label_mm}mm"] + ["auto"] * len(data))
        out += ["#table(", f"  columns: ({widths}),", "  stroke: none,",
                "  inset: (x: 6pt, y: 4.5pt),", "  table.header("]
        out.append(_matrix_header_cell(label_head))
        for c in block.columns[1:]:
            out.append(_matrix_header_cell(_matrix_head_text(c)))
        out.append("  ),")
        out += [_matrix_row(row, data, label_run) for row in block.rows]
        out.append(")")
    else:
        longest_head = max(len(c) for c in block.columns[1:])
        numbered = longest_head > _TURNED_MAX_CHARS
        col_mm = _NUMBERED_COL_MM if numbered else _TURNED_COL_MM
        head_mm = round(longest_head * _TURNED_CHAR_MM + 2, 1)
        per_part = max(1, int((frame_mm - label_mm) // col_mm))
        parts = [data[i:i + per_part] for i in range(0, len(data), per_part)]
        for part in parts:
            if len(parts) > 1:
                out.append(
                    f"#text(size: 9.5pt, fill: muted)[Columns {part[0]} to "
                    f"{part[-1]} of {len(data)}]")
                out.append("#v(0.5mm)")
            widths = ", ".join([f"{label_mm}mm"] + [f"{col_mm}mm"] * len(part))
            out += ["#table(", f"  columns: ({widths}),", "  stroke: none,",
                    "  inset: (x: 6pt, y: 4.5pt),",
                    "  align: (col, row) => "
                    "(if col == 0 { left } else { center }) + "
                    "(if row == 0 { bottom } else { horizon }),",
                    "  table.header("]
            out.append(_matrix_header_cell(label_head))
            for i in part:
                if numbered:
                    body = _matrix_head_text(str(i))
                else:
                    body = (f"#rotate(-90deg, reflow: true)"
                            f"[#block(width: {head_mm}mm)"
                            f"[#align(left)[{_matrix_head_text(block.columns[i])}]]]")
                out.append(_matrix_header_cell(body))
            out.append("  ),")
            out += [_matrix_row(row, part, label_run) for row in block.rows]
            out.append(")")
            out.append("#v(1mm)")
        if numbered:
            out.append("#block[#set text(size: 9.5pt)")
            for i in data:
                out.append(f"  #strong[{i}] {escape_markup(block.columns[i])} \\")
            out.append("]")
    if block.note:
        out.append("#v(0.5mm)")
        out.append(f"#text(size: 9.5pt, fill: muted)[{_escape(block.note)}]")
    out.append("#v(2mm)")
    return out


