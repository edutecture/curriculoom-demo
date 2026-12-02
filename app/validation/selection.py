from __future__ import annotations

import pkgutil
import re
from typing import Iterable, Optional

from app import config

_PREFIX = re.compile(r"^r(\d+)_")


def id_from_module_name(name: str) -> Optional[str]:
    m = _PREFIX.match(name)
    return f"R{int(m.group(1)):02d}" if m else None


def available_ids() -> list[str]:
    from app.validation import rules as rules_pkg
    ids = {i for info in pkgutil.iter_modules(rules_pkg.__path__)
           if (i := id_from_module_name(info.name))}
    return sorted(ids)


def parse(value: str) -> frozenset[str]:
    text = (value or "").strip()
    avail = available_ids()
    low = text.lower()
    if low in ("", "all"):
        return frozenset(avail)
    if low == "none":
        return frozenset()
    wanted = [p.strip().upper() for p in text.split(",") if p.strip()]
    unknown = sorted(set(wanted) - set(avail))
    if unknown:
        raise ValueError(
            f"unknown rule id(s) in CURRICULOOM_RULES: {', '.join(unknown)} "
            f"(available: {', '.join(avail)})")
    return frozenset(wanted)


def selected_ids() -> frozenset[str]:
    return parse(getattr(config, "RULES", ""))


def validate() -> None:
    selected_ids()


def run_ids_of(report: dict) -> list[str]:
    recorded = report.get("rules_run_ids")
    if recorded is None:
        recorded = [r.get("id") for r in report.get("rules", [])]
    return sorted({str(i) for i in recorded if i})


def apply(report: dict, ids: Optional[Iterable[str]] = None) -> dict:
    if not report:
        return report
    from app.validation.engine import STATUSES, worst
    sel = frozenset(selected_ids() if ids is None else ids)
    run = run_ids_of(report)
    out = dict(report)
    rules = [r for r in report.get("rules", [])
             if r.get("id") in sel and r.get("id") in run]
    out["rules"] = rules
    totals = {s: 0 for s in STATUSES}
    for r in rules:
        for f in r.get("findings", []):
            st = f.get("status")
            if st in totals:
                totals[st] += 1
    not_run = sorted(sel - set(run))
    out["summary"] = {
        **{k: v for k, v in totals.items() if v},
        "rules_run": len(rules),
        "findings": sum(totals.values()),
        "worst": worst(r.get("status") for r in rules),
        "complete": bool(sel) and not not_run,
    }
    out["rules_run_ids"] = run
    out["rules_selected"] = sorted(report["rules_selected"]) \
        if report.get("rules_selected") is not None else run
    out["rules_not_run"] = not_run
    out["rules_selected_now"] = sorted(sel)
    return out
