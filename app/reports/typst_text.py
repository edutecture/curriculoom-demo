from __future__ import annotations

import re


COLOURS = {
    "pass": "#16a34a",
    "fail": "#dc2626",
    "warn": "#d97706",
    "manual": "#2563eb",
    "na": "#6b7280",
    "error": "#7c3aed",
}
CHANGE_COLOURS = {
    "changed": "#d97706",
    "added": "#16a34a",
    "removed": "#dc2626",
    "unchanged": "#6b7280",
}

_UNKNOWN_COLOUR = "#000000"

PAPERS = {
    "a4": ("a4", False),
    "a4-landscape": ("a4", True),
    "a3": ("a3", False),
    "a3-landscape": ("a3", True),
    "a2": ("a2", False),
    "a2-landscape": ("a2", True),
}

_ACCENT = "#2563eb"
_INK = "#18181b"
_MUTED = "#52525b"
_ZEBRA = "#f4f4f5"
_ZEBRA_SUMMARY = "#e4e4e7"
_NONE_MARK = "\u2014"
_PLUS_MARK = "+"
_MINUS_MARK = "\u2212"

_DEL_FILL = COLOURS["fail"]
_INS_FILL = COLOURS["pass"]

_WIDE_COLUMNS = frozenset({"finding", "findings", "detail", "details"})

_ESCAPES = ["\\", '"', "#", "$", "*", "_", "@", "<", ">", "`", "[", "]",
            "/", "=", "+", "-", "~", "'"]


_MIN_RUN = 6
_NO_BREAKS = 0
_ZWSP = "\u200b"
_LEADING_ENUM = re.compile(r"^(\d+)\.")
_BIDI_CONTROLS = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069]")
_DOT_RUN = re.compile(r"\.{2,}")
_WIDE_COLUMN = 24


_FRAME_MM = {"a4": 182, "a4-landscape": 269, "a3": 269, "a3-landscape": 392,
             "a2": 392, "a2-landscape": 566}
_CELL_PAD_MM = 4.3
_AUTO_CHAR_MM = 2.3
_RUN_CHAR_MM = 2.9


def _run_limit(widths: list[str], page_size: str = "a3-landscape",
               longest: tuple[int, ...] = ()) -> int:
    frame = _FRAME_MM.get(page_size, _FRAME_MM["a4"])
    autos_mm = sum(
        min(longest[i] if i < len(longest) else _WIDE_COLUMN, _WIDE_COLUMN)
        * _AUTO_CHAR_MM + _CELL_PAD_MM
        for i, w in enumerate(widths) if w != "1fr")
    slack = max(widths.count("1fr"), 1)
    column_mm = (frame - autos_mm) / slack - _CELL_PAD_MM
    return max(_MIN_RUN, int(column_mm / _RUN_CHAR_MM))


def _break_long_runs(text: str, max_run: int) -> str:
    def chop(match: re.Match[str]) -> str:
        run = match.group(0)
        return _ZWSP.join(run[i:i + max_run]
                          for i in range(0, len(run), max_run))
    return re.sub(r"[^\s\u200b]{%d,}" % (max_run + 1), chop, text)


def escape_markup(text: str, max_run: int = _NO_BREAKS) -> str:
    out = _BIDI_CONTROLS.sub("", str(text or ""))
    if max_run:
        out = _break_long_runs(out, max_run)
    for ch in _ESCAPES:
        out = out.replace(ch, "\\" + ch)
    out = out.replace("\r", " ").replace("\n", " ")
    out = _DOT_RUN.sub(lambda m: "\\." * len(m.group(0)), out)
    return _LEADING_ENUM.sub(r"\1\\.", out)


_escape = escape_markup


def _typst_str(text: str) -> str:
    return f'"{_escape(text)}"'


def _content(text: str, max_run: int = _NO_BREAKS) -> str:
    return f"[{escape_markup(text, max_run)}]"


