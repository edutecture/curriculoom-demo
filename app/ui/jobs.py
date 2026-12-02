from __future__ import annotations

import re
import shutil
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Job:
    id: str
    kind: str
    title: str
    created_at: str = field(default_factory=_now)
    finished_at: str = ""
    status: str = "running"
    lines: list[str] = field(default_factory=list)
    error: str = ""
    result: str = ""
    results: list[str] = field(default_factory=list)
    summaries: dict = field(default_factory=dict)
    total: int = 1
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def say(self, message: str) -> None:
        with self._lock:
            self.lines.append(message)

    def set_fields(self, **fields) -> None:
        with self._lock:
            for name, value in fields.items():
                setattr(self, name, value)

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "id": self.id, "kind": self.kind, "title": self.title,
                "created_at": self.created_at, "finished_at": self.finished_at,
                "status": self.status, "lines": list(self.lines),
                "error": self.error, "result": self.result,
                "results": list(self.results), "total": self.total,
                "summaries": dict(self.summaries),
            }


_JOB_ID_RE = re.compile(r"[0-9a-f]{12}")

_jobs: dict[str, Job] = {}
_registry_lock = threading.Lock()
_MAX_JOBS = 50
MAX_RUNNING_JOBS = 3


def get(job_id: str) -> Optional[Job]:
    with _registry_lock:
        return _jobs.get(job_id)


def running_count() -> int:
    with _registry_lock:
        return sum(1 for j in _jobs.values() if j.status == "running")


def running_snapshot_count() -> int:
    with _registry_lock:
        return sum(1 for j in _jobs.values()
                   if j.status == "running" and j.kind == "dump")


def _register_locked(job: Job) -> None:
    _jobs[job.id] = job
    if len(_jobs) > _MAX_JOBS:
        for jid in sorted(_jobs, key=lambda j: _jobs[j].created_at):
            if len(_jobs) <= _MAX_JOBS:
                break
            if _jobs[jid].status != "running":
                del _jobs[jid]


def _register(job: Job) -> None:
    with _registry_lock:
        _register_locked(job)


class SnapshotCapacityError(RuntimeError): ...


def _register_capped(job: Job) -> None:
    with _registry_lock:
        running = sum(1 for j in _jobs.values()
                      if j.status == "running" and j.kind == "dump")
        if running >= MAX_RUNNING_JOBS:
            raise SnapshotCapacityError(
                f"Too many snapshot jobs are already running ({running}) - wait "
                "for one to finish before starting another.")
        _register_locked(job)


def _rebuild_index_defensively(job: Job) -> None:
    try:
        from app.store.index import rebuild
        rebuild()
        job.say("Search index rebuilt.")
    except Exception as e:  # noqa: BLE001 — includes ImportError by design
        job.say(f"Index rebuild skipped: {e}")


def _validate_defensively(job: Job, dump) -> dict:
    try:
        status = str((dump.manifest() or {}).get("status") or "")
        if not status.startswith("complete"):
            job.say(f"Not validating {dump.dump_id}: snapshot status is "
                    f"{status!r} — a partial snapshot would under-report.")
            return {}
        from app.validation import selection
        if not selection.selected_ids():
            job.say("No checks are selected (CURRICULOOM_RULES=none) - nothing "
                    "was validated; the stored report is kept.")
            return {}
        from app.validation.engine import run_validation
        report = run_validation(dump)
        dump.write_validation(report)
        s = report.get("summary", {})
        job.say(f"Validated {dump.dump_id}: {s.get('fail', 0)} fail, "
                f"{s.get('warn', 0)} warn, {s.get('manual', 0)} to review.")
        return s
    except Exception as e:  # noqa: BLE001 — a report must never break a dump
        job.say(f"Validation skipped: {e}")
        return {}


MAX_RUNNING_REPORT_JOBS = 2
REPORT_FORMATS = ("md", "pdf")


def running_report_count() -> int:
    with _registry_lock:
        return sum(1 for j in _jobs.values()
                   if j.status == "running" and j.kind == "report")


def report_jobs() -> list["Job"]:
    with _registry_lock:
        jobs = [j for j in _jobs.values() if j.kind == "report"]
    return sorted(jobs, key=lambda j: j.created_at, reverse=True)


def _live_report_dirs() -> set[str]:
    with _registry_lock:
        return {j.id for j in _jobs.values()
                if j.status == "running" and j.kind == "report"}


def _sweepable(configured, root: Path, dumps: Path) -> bool:
    raw = str(configured).strip()
    if not raw or raw == ".":
        return False
    if root == Path(root.anchor):
        return False
    if root == dumps or _is_within(dumps, root):
        return False
    return True


def _is_within(child: Path, parent: Path) -> bool:
    try:
        return child.is_relative_to(parent)
    except (OSError, ValueError):        # pragma: no cover — defensive
        return False


def gc_reports(keep: Optional[int] = None,
               protect: tuple[str, ...] = ()) -> list[str]:
    from app import config
    keep = config.REPORTS_KEEP if keep is None else keep
    try:
        root = Path(config.REPORTS_DIR).resolve()
        dumps = Path(config.DUMPS_DIR).resolve()
    except OSError:
        return []
    if not _sweepable(config.REPORTS_DIR, root, dumps) or not root.is_dir():
        return []

    live = _live_report_dirs() | set(protect)
    candidates = []
    for p in root.iterdir():
        if p.is_symlink() or not p.is_dir():
            continue
        if not _JOB_ID_RE.fullmatch(p.name):
            continue
        if p.resolve().parent != root:
            continue
        if p.name not in live:
            candidates.append(p)
    candidates.sort(key=lambda p: p.stat().st_mtime)
    live_on_disk = sum(1 for name in live if (root / name).is_dir())
    budget = max(keep - live_on_disk, 0)
    removed = []
    while len(candidates) > budget:
        victim = candidates.pop(0)
        shutil.rmtree(victim, ignore_errors=True)
        if not victim.exists():
            removed.append(victim.name)
    return removed


class ReportCapacityError(RuntimeError): ...


def start_report(spec, fmt: str = "md") -> "Job":
    from app import config

    job = Job(id=uuid.uuid4().hex[:12], kind="report", title="Report")
    with _registry_lock:
        running = sum(1 for j in _jobs.values()
                      if j.status == "running" and j.kind == "report")
        if running >= MAX_RUNNING_REPORT_JOBS:
            raise ReportCapacityError(
                f"{running} report(s) already rendering (limit "
                f"{MAX_RUNNING_REPORT_JOBS}). Try again when one finishes.")
        _register_locked(job)

    def work() -> None:
        try:
            from app.reports import build as report_build
            from app.reports import compile as report_compile
            from app.reports import render_md, render_typst

            job.set_fields(title=f"{spec.kind.title()} report")
            if fmt not in REPORT_FORMATS:
                raise ValueError(
                    f"unknown report format {fmt!r} — expected one of: "
                    + ", ".join(REPORT_FORMATS))
            out_dir = config.REPORTS_DIR / job.id
            out_dir.mkdir(parents=True, exist_ok=True)
            job.say(f"Building the {spec.kind} report…")
            doc = report_build.build(spec)
            job.say(f"{len(doc.sections)} section(s).")

            written: list[str] = []
            if fmt == "pdf":
                src = out_dir / "report.typ"
                src.write_text(render_typst.render(doc, spec.page_size),
                               encoding="utf-8")
                written.append(src.name)
                job.set_fields(results=list(written), result=src.name)
                job.say("Compiling with typst…")
                pdf = report_compile.compile_pdf(src)
                written.append(pdf.name)
                job.set_fields(result=pdf.name)
            else:
                md = out_dir / "report.md"
                md.write_text(render_md.render(doc), encoding="utf-8")
                written.append(md.name)
                job.set_fields(result=md.name)

            job.set_fields(results=list(written), status="done")
            job.say(f"Wrote {', '.join(written)}.")
        except Exception as e:
            job.say(f"FAILED: {e}")
            job.set_fields(error=str(e), status="failed")
        finally:
            job.set_fields(finished_at=_now())
            for gone in gc_reports(protect=(job.id,)):
                job.say(f"Retention: removed old report {gone}.")

    threading.Thread(target=work, name=f"report-{job.id}", daemon=True).start()
    return job


def start_snapshot(source, request) -> "Job":
    job = Job(id=uuid.uuid4().hex[:12], kind="dump",
              title=f"Snapshot {request.programme_id}")
    _register_capped(job)

    def work() -> None:
        try:
            from app.sources.ingest import DuplicateSnapshot, store_snapshot
            job.say(f"Acquiring programme {request.programme_id} from the "
                    f"{getattr(source, 'kind', 'unknown')} source…")
            try:
                dump = store_snapshot(source.fetch(request))
            except DuplicateSnapshot as dup:
                job.say(str(dup))
                job.set_fields(result=dup.dump_id, results=[dup.dump_id],
                               error=f"No change since {dup.dump_id}", status="done")
                return
            job.set_fields(result=dump.dump_id, results=[dump.dump_id])
            job.say(f"Stored {dump.dump_id}.")
            summary = _validate_defensively(job, dump)
            if summary:
                job.summaries[dump.dump_id] = summary
            _rebuild_index_defensively(job)
            job.set_fields(status="done")
        except Exception as e:  # noqa: BLE001 — surfaced in the UI, never a traceback
            job.say(f"FAILED: {e}")
            job.set_fields(error=str(e), status="failed")
        finally:
            job.set_fields(finished_at=_now())

    threading.Thread(target=work, name=f"snapshot-{job.id}", daemon=True).start()
    return job
