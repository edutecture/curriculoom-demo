from __future__ import annotations

import importlib
import pkgutil
import traceback
from typing import Collection, Optional
from dataclasses import dataclass, field, asdict

from app import __version__
from app.store import archive
from app.store.archive import Dump, utcnow
from app.validation.context import ModelContext

SCHEMA_VERSION = 2

STATUSES = ("pass", "fail", "warn", "manual", "na", "error")
_SEVERITY = {"fail": 0, "error": 1, "warn": 2, "manual": 3, "pass": 4, "na": 5}

RULE_GROUPS = {
    "reviewer": "Reviewer checks",
    "consistency": "Data consistency — data hygiene, not a syllabus defect",
}
DEFAULT_GROUP = "reviewer"


def group_label(group: str) -> str:
    return RULE_GROUPS.get(group or DEFAULT_GROUP, RULE_GROUPS[DEFAULT_GROUP])


@dataclass
class Finding:
    rule_id: str
    status: str
    scope: str
    scope_name: str
    message: str
    evidence: dict = field(default_factory=dict)

    def __post_init__(self):
        if self.status not in STATUSES:
            raise ValueError(f"invalid status {self.status!r} (rule {self.rule_id})")


def discover_rules(only: Optional[Collection[str]] = None) -> list:
    from app.validation import rules as rules_pkg
    from app.validation import selection
    mods = []
    for info in pkgutil.iter_modules(rules_pkg.__path__):
        if info.name.startswith("_"):
            continue
        if only is not None and selection.id_from_module_name(info.name) not in only:
            continue
        mod = importlib.import_module(f"{rules_pkg.__name__}.{info.name}")
        if hasattr(mod, "RULE") and hasattr(mod, "run"):
            mods.append(mod)
    return sorted(mods, key=lambda m: (m.RULE.get("order", 999), m.RULE["id"]))


_ERROR_MSG_MAX = 200


def worst(statuses) -> str:
    statuses = list(statuses)
    if not statuses:
        return "na"
    return min(statuses, key=lambda s: _SEVERITY.get(s, 99))


def refusal(dump: Dump) -> str:
    from app.validation import selection
    if not selection.selected_ids():
        return ("No checks are selected (CURRICULOOM_RULES=none), so nothing can "
                "be validated; the stored report is kept.")
    if dump.in_progress():
        return f"Snapshot {dump.dump_id} is still being written; it cannot be validated yet."
    status = str((dump.manifest() or {}).get("status") or "")
    if not status.startswith("complete"):
        return (f"Snapshot {dump.dump_id} is not complete (status {status or 'unknown'!r}); "
                "it cannot be validated yet.")
    state = dump.model_state()
    if state == "unsupported":
        return (f"Snapshot {dump.dump_id}: snapshot format version is not supported "
                "by this installation; it cannot be validated.")
    if state == "unreadable":
        return (f"Snapshot {dump.dump_id}: its model.json is truncated or corrupt; "
                "it cannot be validated.")
    return ""


def run_validation(dump: Dump, only_rules: Optional[Collection[str]] = None) -> dict:
    from app.validation import selection
    wanted = (selection.selected_ids() if only_rules is None
              else frozenset(only_rules) & frozenset(selection.available_ids()))
    model = dump.model()
    if not model:
        raise RuntimeError(f"dump {dump.dump_id}: model.json is missing or empty "
                           "— the snapshot has no model; recreate it")
    ctx = ModelContext(model)
    manifest = dump.manifest()

    report = {
        "schema_version": SCHEMA_VERSION,
        "vocabulary": archive.VOCABULARY,
        "dump_id": dump.dump_id,
        "tool_version": __version__,
        "run_at": utcnow(),
        "programme": {k: ctx.programme()[k] for k in ("id", "name", "curricula")
                      if k in ctx.programme()},
        "rules": [],
        "rules_selected": sorted(wanted),
        "summary": {},
    }

    totals = {s: 0 for s in STATUSES}
    for mod in discover_rules(only=wanted):
        meta = mod.RULE
        if meta["id"] not in wanted:
            continue
        try:
            findings = list(mod.run(ctx))
        except Exception as exc:
            archive.audit("rule_crashed", {
                "dump_id": dump.dump_id, "rule_id": meta["id"],
                "error": f"{type(exc).__name__}: {exc}"[:_ERROR_MSG_MAX],
                "traceback": traceback.format_exc(limit=8)},
                manifest.get("source_user"))
            findings = [Finding(meta["id"], "error", "programme",
                                ctx.programme().get("name", ""),
                                f"internal error in rule {meta['id']} — the "
                                "check could not be run",
                                {"error_type": type(exc).__name__,
                                 "error_message": str(exc)[:_ERROR_MSG_MAX]})]
        counts = {s: 0 for s in STATUSES}
        for f in findings:
            counts[f.status] += 1
            totals[f.status] += 1
        report["rules"].append({
            **meta,
            "status": worst(f.status for f in findings),
            "counts": {k: v for k, v in counts.items() if v},
            "findings": [asdict(f) for f in findings],
        })

    report["rules_run_ids"] = sorted(r["id"] for r in report["rules"])
    report["summary"] = {
        **{k: v for k, v in totals.items() if v},
        "rules_run": len(report["rules"]),
        "findings": sum(totals.values()),
        "worst": worst(r["status"] for r in report["rules"]),
        "complete": bool(report["rules"]),
    }
    archive.audit("validated", {
        "dump_id": dump.dump_id, "summary": report["summary"]},
        manifest.get("source_user"))
    return report
