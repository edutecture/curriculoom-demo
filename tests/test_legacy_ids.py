from __future__ import annotations

import copy


from app import extensions
from app.validation import legacy_ids, selection

RENAMED = {"R06": "R04", "R10": "R05", "R12": "R12", "R13": "R06", "R14": "R07"}
RETIRED = {"R17"}
NEW_IDS = sorted(RENAMED.values())


def _finding(rule_id: str, status: str = "fail") -> dict:
    return {"rule_id": rule_id, "status": status, "scope": "course:201",
            "scope_name": "Course Alpha", "message": f"finding of {rule_id}",
            "evidence": {"rule": rule_id}}


def _rule(rule_id: str, findings: list[dict]) -> dict:
    return {"id": rule_id, "title": f"title {rule_id}", "checklist": "",
            "group": "reviewer", "order": 1, "description": "d",
            "status": "fail", "counts": {"fail": len(findings)},
            "findings": findings}


def _v1_report() -> dict:
    old_ids = sorted(set(RENAMED) | RETIRED)
    assert len(old_ids) == 6
    return {
        "dump_id": "20260101T000000Z__programme-100__v1",
        "run_at": "2026-01-01T00:00:00+00:00",
        "rules": [_rule(i, [_finding(i)]) for i in old_ids],
        "rules_selected": old_ids,
        "rules_run_ids": old_ids,
        "summary": {"fail": 6, "rules_run": 6, "findings": 6,
                    "worst": "fail", "complete": True},
    }


def test_map_is_the_scheme_1_to_2_renumbering():
    assert legacy_ids.SCHEME == 2
    assert RENAMED.items() <= dict(legacy_ids.RENAMED_V1_TO_V2).items()
    assert RETIRED <= set(legacy_ids.RETIRED_V1)
    if not extensions.rule_renumbering():
        assert dict(legacy_ids.RENAMED_V1_TO_V2) == RENAMED
        assert frozenset(legacy_ids.RETIRED_V1) == RETIRED


def test_map_lands_on_distinct_ids_and_never_renames_a_retired_one():
    assert len(set(RENAMED.values())) == len(RENAMED)
    assert set(RENAMED).isdisjoint(RETIRED)
    assert set(legacy_ids.RENAMED_V1_TO_V2).isdisjoint(legacy_ids.RETIRED_V1)


def test_scheme1_rule_ids_are_renamed():
    out = legacy_ids.translate_report(_v1_report())
    assert [r["id"] for r in out["rules"]] == NEW_IDS
    assert out["rules_run_ids"] == NEW_IDS
    assert out["rules_selected"] == NEW_IDS
    for rule in out["rules"]:
        assert [f["rule_id"] for f in rule["findings"]] == [rule["id"]]


def test_retired_rules_and_their_findings_are_dropped():
    out = legacy_ids.translate_report(_v1_report())
    assert {r["id"] for r in out["rules"]} == set(NEW_IDS)
    messages = []
    for rule in out["rules"]:
        for f in rule["findings"]:
            assert f["rule_id"] == rule["id"]
            messages.append(f["message"])
    assert len(messages) == 5
    assert set(messages).isdisjoint({f"finding of {r}" for r in RETIRED})


def test_finding_with_a_retired_id_inside_a_kept_rule_is_dropped():
    rep = _v1_report()
    rep["rules"] = [_rule("R06", [_finding("R06"), _finding("R17")])]
    out = legacy_ids.translate_report(rep)
    assert [r["id"] for r in out["rules"]] == ["R04"]
    assert [f["rule_id"] for f in out["rules"][0]["findings"]] == ["R04"]
    assert [f["message"] for f in out["rules"][0]["findings"]] == ["finding of R06"]


def test_translation_is_stamped_and_the_input_is_not_mutated():
    rep = _v1_report()
    before = copy.deepcopy(rep)
    out = legacy_ids.translate_report(rep)
    assert rep == before
    assert out["schema_version"] == 2
    assert out["rule_ids_translated_from"] == 1


def test_missing_schema_version_counts_as_scheme1():
    rep = _v1_report()
    assert "schema_version" not in rep
    out = legacy_ids.translate_report(rep)
    assert out["rule_ids_translated_from"] == 1
    assert [r["id"] for r in out["rules"]] == NEW_IDS


def test_explicit_schema_version_1_is_scheme1():
    rep = {**_v1_report(), "schema_version": 1}
    out = legacy_ids.translate_report(rep)
    assert out["schema_version"] == 2
    assert [r["id"] for r in out["rules"]] == NEW_IDS


def test_scheme2_passes_through_unchanged():
    rep = {**_v1_report(), "schema_version": 2}
    rep["rules"] = [_rule("R06", [_finding("R06")])]
    out = legacy_ids.translate_report(rep)
    assert out is rep
    assert out == {**_v1_report(), "schema_version": 2,
                   "rules": [_rule("R06", [_finding("R06")])]}


def test_empty_report_passes_through():
    assert legacy_ids.translate_report({}) == {}


def test_summary_consistent_after_selection_apply():
    translated = legacy_ids.translate_report(_v1_report())
    everything = selection.apply(translated, ids=NEW_IDS)
    assert everything["summary"]["rules_run"] == 5
    assert everything["summary"]["findings"] == 5
    assert everything["summary"]["fail"] == 5
    assert everything["summary"]["complete"] is True
    assert everything["rules_not_run"] == []

    some = selection.apply(translated, ids=["R04", "R06"])
    assert [r["id"] for r in some["rules"]] == ["R04", "R06"]
    assert some["summary"]["rules_run"] == 2
    assert some["summary"]["findings"] == 2
    assert some["summary"]["complete"] is True


def test_other_rule_id_lists_are_translated_too():
    rep = _v1_report()
    rep["rules_not_run"] = ["R14", "R17"]
    rep["rules_selected_now"] = ["R06", "R13"]
    out = legacy_ids.translate_report(rep)
    assert out["rules_not_run"] == ["R07"]
    assert out["rules_selected_now"] == ["R04", "R06"]
