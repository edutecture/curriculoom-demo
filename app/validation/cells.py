from __future__ import annotations

import html
import re
from typing import Any

from app import extensions


def is_filled(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict)):
        return len(value) > 0
    return True


def id_order(value: Any) -> tuple:
    s = str(value)
    if s.isascii() and s.isdigit():
        return (0, int(s), "")
    return (1, 0, s)


def id_list(value: Any) -> list[str]:
    if value is None or isinstance(value, bool):
        return []
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value if v is not None and not isinstance(v, bool)]
    return [str(value)]


_ALIASES = extensions.label_aliases()
_YES = ("yes",) + tuple(_ALIASES.get("yes", ()))
_NO = ("no",) + tuple(_ALIASES.get("no", ()))

_PLAIN_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)")

MAX_TEXT_CHARS = 200_000


def _strip_tags(text: str) -> str:
    out: list[str] = []
    pos = 0
    i = text.find("<")
    while i != -1:
        gt = text.find(">", i + 1)
        if gt == -1:
            break
        if gt == i + 1:
            i = text.find("<", gt)
            continue
        out.append(text[pos:i])
        out.append(" ")
        pos = gt + 1
        i = text.find("<", pos)
    out.append(text[pos:])
    return "".join(out)

_PM_STRUCTURAL_KEYS = frozenset({"type", "attrs", "marks"})

_PM_NODE_KEYS = _PM_STRUCTURAL_KEYS | {"text", "content"}


def as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return (html.unescape(_strip_tags(value[:MAX_TEXT_CHARS]))
                .replace("\u00a0", " ").strip())
    if isinstance(value, list):
        return " ".join(t for t in (as_text(v) for v in value) if t)
    if isinstance(value, dict):
        if isinstance(value.get("type"), str) and value.keys() <= _PM_NODE_KEYS:
            parts = []
            if isinstance(value.get("text"), str):
                parts.append(value["text"][:MAX_TEXT_CHARS]
                             .replace("&nbsp;", " ").strip())
            if "content" in value:
                parts.append(as_text(value["content"]))
            return " ".join(p for p in parts if p)
        for key in ("content", "text", "value", "html", "delta"):
            if key in value:
                return as_text(value[key])
        return " ".join(t for t in (as_text(v) for k, v in value.items()
                                    if k not in _PM_STRUCTURAL_KEYS and k != "id")
                        if t)
    return str(value)


def _rows(section: Any) -> dict:
    if not isinstance(section, dict) or not section:
        return {}
    if all(row is not None for row in section.values()):
        return section
    return {key: row for key, row in section.items() if row is not None}


