from __future__ import annotations

import copy
import json
from datetime import datetime, timezone
from pathlib import Path

from app.sources.base import (ProgrammeRef, Snapshot, SnapshotRequest,
                              SourceStatus)

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "demo" / "snapshots"


def _templates() -> list[tuple[dict, Path]]:
    out = []
    if TEMPLATES_DIR.is_dir():
        for d in sorted(TEMPLATES_DIR.iterdir()):
            mf = d / "manifest.json"
            if mf.is_file() and (d / "model.json").is_file():
                out.append((json.loads(mf.read_text(encoding="utf-8")), d))
    return out


def _pid(man: dict) -> str:
    prog = man.get("programme") or {}
    return str(prog.get("id") or man.get("programme_id") or "")


def _capture(man: dict) -> str:
    return str(man.get("capture") or man.get("label") or "")


def _semester(man: dict) -> str:
    return str((man.get("scope") or {}).get("semester") or "")


def _block(man: dict) -> str:
    return str((man.get("scope") or {}).get("block") or "")


class DemoSource:
    kind = "demo"

    def status(self) -> SourceStatus:
        n = len(_templates())
        return SourceStatus("demo", "ready" if n else "not_configured",
                            f"{n} fictional template(s)" if n else "no demo templates found")

    def list_programmes(self) -> list[ProgrammeRef]:
        seen: dict[str, dict] = {}
        for man, _ in _templates():
            pid = _pid(man)
            if not pid:
                continue
            entry = seen.setdefault(pid, {
                "name": str((man.get("programme") or {}).get("name") or pid),
                "years": set(), "captures": []})
            ay = str(man.get("academic_year") or "")
            if ay:
                entry["years"].add(ay)
                pair = (ay, _capture(man))
                if pair not in entry["captures"]:
                    entry["captures"].append(pair)
        return [ProgrammeRef(pid, e["name"], tuple(sorted(e["years"])),
                             tuple(sorted(e["captures"])))
                for pid, e in seen.items()]

    def _select(self, request: SnapshotRequest) -> tuple[dict, Path]:
        mine = [(m, d) for m, d in _templates() if _pid(m) == request.programme_id]
        if not mine:
            known = ", ".join(sorted({_pid(m) for m, _ in _templates()})) or "none"
            raise ValueError(f"unknown demo programme {request.programme_id!r} "
                             f"(available: {known})")
        years = sorted({str(m.get("academic_year") or "") for m, _ in mine})
        ay = request.academic_year or years[-1]
        in_year = [(m, d) for m, d in mine if str(m.get("academic_year") or "") == ay]
        if not in_year:
            raise ValueError(f"demo programme {request.programme_id} has no academic "
                             f"year {ay!r} (available: {', '.join(years)})")
        names = ", ".join(sorted(_capture(m) for m, _ in in_year))
        if request.label:
            named = [(m, d) for m, d in in_year if _capture(m) == request.label]
            if not named:
                raise ValueError(
                    f"demo programme {request.programme_id} {ay} has no capture "
                    f"{request.label!r} (available: {names})")
            man, d = named[0]
            if request.semester and request.semester != _semester(man):
                raise ValueError(f"capture {request.label!r} is scoped to semester "
                                 f"{_semester(man) or '(whole year)'!r}, not "
                                 f"{request.semester!r}")
        else:
            wanted = request.semester
            pool = [(m, d) for m, d in in_year if _semester(m) == wanted]
            if not pool:
                raise ValueError(
                    f"demo programme {request.programme_id} {ay} has no capture for "
                    f"semester {wanted!r} (available: {names})")
            man, d = max(pool, key=lambda t: str(t[0].get("finished_at") or ""))
        if request.block != _block(man):
            raise ValueError(f"capture {_capture(man)!r} has block scope "
                             f"{_block(man)!r}, not {request.block!r}")
        return man, d

    def fetch(self, request: SnapshotRequest) -> Snapshot:
        man, d = self._select(request)
        manifest = copy.deepcopy(man)
        model = json.loads((d / "model.json").read_text(encoding="utf-8"))
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        manifest["started_at"] = manifest["finished_at"] = now
        manifest["captured_at"] = now
        manifest["label"] = _capture(man)
        manifest["source"] = {"kind": "demo"}
        model["built_at"] = now
        return Snapshot(manifest=manifest, model=model)
