from __future__ import annotations

from app import config
from app.sources.base import (ProgrammeRef, Snapshot, SnapshotRequest,
                              SourceNotConfigured, SourceStatus)

_MISSING = "The curriculum API integration is not configured. No snapshots can be created."


class ApiSource:
    kind = "api"

    def status(self) -> SourceStatus:
        if config._env("SOURCE_API_URL") and config._env("SOURCE_API_TOKEN"):
            return SourceStatus("api", "not_configured", "integration not implemented")
        return SourceStatus("api", "not_configured", _MISSING)

    def list_programmes(self) -> list[ProgrammeRef]:
        raise SourceNotConfigured(self.status().detail)

    def fetch(self, request: SnapshotRequest) -> Snapshot:
        raise SourceNotConfigured(self.status().detail)
