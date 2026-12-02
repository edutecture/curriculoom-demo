from __future__ import annotations

from app import config
from app.sources.base import SnapshotSource

MODES = ("api", "demo")


def validate_mode() -> None:
    if config.SOURCE_MODE not in MODES:
        raise ValueError(
            f"unknown CURRICULOOM_SOURCE {config.SOURCE_MODE!r}: expected one of "
            + ", ".join(MODES))


def active_source() -> SnapshotSource:
    validate_mode()
    if config.SOURCE_MODE == "demo":
        from app.sources.demo import DemoSource
        return DemoSource()
    from app.sources.api import ApiSource
    return ApiSource()
