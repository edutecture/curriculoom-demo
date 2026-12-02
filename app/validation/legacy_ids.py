from __future__ import annotations

import copy
from typing import Optional

from app import extensions

SCHEME = 2

_EXTRA = extensions.rule_renumbering()

RENAMED_V1_TO_V2: dict[str, str] = {
    "R06": "R04", "R10": "R05", "R12": "R12", "R13": "R06", "R14": "R07",
    **_EXTRA.get("renamed", {}),
}

RETIRED_V1: frozenset[str] = frozenset({"R17", *_EXTRA.get("retired", ())})

_ID_LIST_KEYS = ("rules_run_ids", "rules_selected", "rules_not_run",
                 "rules_selected_now")


def translate_rule_id(rule_id: str) -> Optional[str]:
    if rule_id in RETIRED_V1:
        return None
    return RENAMED_V1_TO_V2.get(rule_id, rule_id)


def _is_scheme1(report: dict) -> bool:
    version = report.get("schema_version")
    return not isinstance(version, int) or version < SCHEME


def _translate_ids(values) -> list:
    out = []
    for value in values or []:
        new = translate_rule_id(str(value))
        if new is not None and new not in out:
            out.append(new)
    return sorted(out)


def translate_report(report: dict) -> dict:
    if not report or not _is_scheme1(report):
        return report
    out = copy.deepcopy(report)
    rules = []
    for rule in report.get("rules") or []:
        new_id = translate_rule_id(str(rule.get("id", "")))
        if new_id is None:
            continue
        kept = copy.deepcopy(rule)
        kept["id"] = new_id
        findings = []
        for finding in rule.get("findings") or []:
            f_new = translate_rule_id(str(finding.get("rule_id", "")))
            if f_new is None:
                continue
            f = copy.deepcopy(finding)
            f["rule_id"] = f_new
            findings.append(f)
        kept["findings"] = findings
        rules.append(kept)
    rules.sort(key=lambda r: r["id"])
    out["rules"] = rules
    for key in _ID_LIST_KEYS:
        if report.get(key) is not None:
            out[key] = _translate_ids(report[key])
    out["schema_version"] = SCHEME
    out["rule_ids_translated_from"] = 1
    return out
