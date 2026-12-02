from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


class SourceNotConfigured(RuntimeError): ...


@dataclass(frozen=True)
class ProgrammeRef:
    programme_id: str
    name: str
    academic_years: tuple[str, ...] = ()
    captures: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class SnapshotRequest:
    programme_id: str
    academic_year: str = ""
    label: str = ""
    semester: str = ""
    block: str = ""


@dataclass(frozen=True)
class SourceStatus:
    kind: str
    state: str
    detail: str = ""


@dataclass
class Snapshot:
    manifest: dict = field(default_factory=dict)
    model: dict = field(default_factory=dict)


@runtime_checkable
class SnapshotSource(Protocol):
    kind: str

    def status(self) -> SourceStatus: ...

    def list_programmes(self) -> list[ProgrammeRef]: ...

    def fetch(self, request: SnapshotRequest) -> Snapshot: ...
