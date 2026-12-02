from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator


@dataclass(frozen=True)
class Row:
    cells: tuple[str, ...]
    status: str = ""
    change_kind: str = ""
    acknowledged: bool = False
    ack_note: str = ""
    ref: str = ""
    listed: bool = False


@dataclass(frozen=True)
class Block:
    title: str
    columns: tuple[str, ...] = ()
    rows: tuple[Row, ...] = ()
    note: str = ""

    def __post_init__(self) -> None:
        if self.rows and not self.columns:
            raise ValueError(f"block {self.title!r} has rows but no columns")


@dataclass(frozen=True)
class Section:
    key: str
    title: str
    subtitle: str = ""
    columns: tuple[str, ...] = ()
    rows: tuple[Row, ...] = ()
    note: str = ""
    blocks: tuple[Block, ...] = ()

    def __post_init__(self) -> None:
        if self.rows and not self.columns:
            raise ValueError(f"section {self.key!r} has rows but no columns")


@dataclass(frozen=True)
class ReportDoc:
    title: str
    kind: str
    meta: tuple[tuple[str, str], ...] = ()
    warnings: tuple[str, ...] = ()
    summary_columns: tuple[str, ...] = ()
    summary_rows: tuple[Row, ...] = ()
    sections: tuple[Section, ...] = ()


def iter_cells(doc: ReportDoc) -> Iterator[str]:
    yield doc.title
    yield from doc.warnings
    for label, value in doc.meta:
        yield label
        yield value
    yield from doc.summary_columns
    for row in doc.summary_rows:
        yield from row.cells
    for section in doc.sections:
        yield section.key
        yield section.title
        yield section.subtitle
        yield section.note
        yield from section.columns
        for row in section.rows:
            yield from row.cells
            if row.ack_note:
                yield row.ack_note
        for block in section.blocks:
            yield block.title
            yield block.note
            yield from block.columns
            for row in block.rows:
                yield from row.cells
