from __future__ import annotations

import json
import sys
import textwrap

import pytest

from app.validation import engine
from app.validation import rules as rules_pkg
from conftest import small_model_dict, write_dump


RULE_IDS = {f"R{i:02d}" for i in range(1, 13)}


def test_every_rule_declares_the_full_metadata_contract():
    mods = engine.discover_rules()
    assert mods
    assert {m.RULE["id"] for m in mods} <= RULE_IDS
    orders = []
    for mod in mods:
        meta = mod.RULE
        assert callable(mod.run)
        assert {"id", "title", "checklist", "description", "group",
                "order"} <= set(meta), meta["id"]
        assert meta["group"] in engine.RULE_GROUPS, meta["id"]
        assert isinstance(meta["order"], int), meta["id"]
        orders.append(meta["order"])
    assert len(set(orders)) == len(orders), "two rules claim the same order"


def test_discover_rules_orders_reviewer_checks_before_data_consistency():
    mods = engine.discover_rules()
    ids = [m.RULE["id"] for m in mods]
    by_id = {m.RULE["id"]: m.RULE for m in mods}
    assert ids == [m.RULE["id"] for m in sorted(
        mods, key=lambda m: (m.RULE["order"], m.RULE["id"]))]
    groups = [by_id[i]["group"] for i in ids]
    if "consistency" in groups and "reviewer" in groups:
        assert max(i for i, g in enumerate(groups) if g == "reviewer") < \
            min(i for i, g in enumerate(groups) if g == "consistency")


def test_group_label_falls_back_to_reviewer_for_an_unknown_group():
    assert engine.group_label("consistency") == engine.RULE_GROUPS["consistency"]
    assert engine.group_label("") == engine.RULE_GROUPS["reviewer"]
    assert engine.group_label("nonsense") == engine.RULE_GROUPS["reviewer"]


@pytest.mark.parametrize("statuses,expected", [
    ([], "na"),
    (["pass"], "pass"),
    (["pass", "na"], "pass"),
    (["pass", "manual"], "manual"),
    (["pass", "warn", "manual"], "warn"),
    (["warn", "error"], "error"),
    (["error", "fail", "warn"], "fail"),
])
def test_worst_rollup(statuses, expected):
    assert engine.worst(statuses) == expected


def test_finding_rejects_invalid_status():
    with pytest.raises(ValueError, match="invalid status"):
        engine.Finding("R06", "great", "programme", "x", "msg")


def test_run_validation_rolls_statuses_up(tmp_data):
    dump = write_dump("20260914T000001Z__programme-100__engine",
                      model=small_model_dict())
    report = engine.run_validation(dump, only_rules={"R06"})
    (rule,) = report["rules"]
    assert rule["id"] == "R06"
    assert rule["counts"] == {"pass": 2}
    assert rule["status"] == "pass"
    assert report["summary"]["worst"] == "pass"
    assert report["summary"]["findings"] == 2


def test_run_validation_without_model_raises(tmp_data):
    dump = write_dump("20260914T000002Z__programme-100__nomodel")
    with pytest.raises(RuntimeError,
                       match="model.json is missing or empty — the snapshot has no model"):
        engine.run_validation(dump)


@pytest.fixture
def crashing_rule(tmp_path, monkeypatch):
    rules_dir = tmp_path / "fake_rules"
    rules_dir.mkdir()
    (rules_dir / "r99_crash.py").write_text(textwrap.dedent("""\
        RULE = {"id": "R99", "title": "Always crashes", "checklist": "",
                "description": "test-injected rule that raises"}

        def run(ctx):
            raise RuntimeError("boom: injected crash")
    """), encoding="utf-8")
    monkeypatch.setattr(rules_pkg, "__path__",
                        list(rules_pkg.__path__) + [str(rules_dir)])
    yield "R99"
    sys.modules.pop("app.validation.rules.r99_crash", None)


def test_crashing_rule_becomes_error_finding(tmp_data, crashing_rule):
    from app.validation import selection
    assert len(engine.discover_rules()) == len(selection.available_ids())
    dump = write_dump("20260914T000003Z__programme-100__crash",
                      model=small_model_dict())
    report = engine.run_validation(dump, only_rules={crashing_rule})
    (rule,) = report["rules"]
    assert rule["id"] == "R99"
    assert rule["status"] == "error"
    (finding,) = rule["findings"]
    assert finding["status"] == "error"
    assert finding["message"] == ("internal error in rule R99 — the check "
                                  "could not be run")
    assert finding["evidence"] == {"error_type": "RuntimeError",
                                   "error_message": "boom: injected crash"}
    blob = json.dumps(report)
    assert "Traceback" not in blob and "r99_crash.py" not in blob
    assert report["summary"]["worst"] == "error"
    from app.store import archive
    (event,) = [e for e in archive.read_audit() if e["event"] == "rule_crashed"]
    assert event["detail"]["rule_id"] == "R99"
    assert "Traceback" in event["detail"]["traceback"]


def test_crash_message_is_truncated(tmp_data, tmp_path, monkeypatch):
    rules_dir = tmp_path / "long_rules"
    rules_dir.mkdir()
    (rules_dir / "r98_long.py").write_text(textwrap.dedent("""\
        RULE = {"id": "R98", "title": "t", "checklist": "", "description": "d"}

        def run(ctx):
            raise ValueError("x" * 5000)
    """), encoding="utf-8")
    monkeypatch.setattr(rules_pkg, "__path__",
                        list(rules_pkg.__path__) + [str(rules_dir)])
    try:
        dump = write_dump("20260914T000009Z__programme-100__long",
                          model=small_model_dict())
        report = engine.run_validation(dump, only_rules={"R98"})
    finally:
        sys.modules.pop("app.validation.rules.r98_long", None)
    (finding,) = report["rules"][0]["findings"]
    assert len(finding["evidence"]["error_message"]) == 200


def test_run_validation_writes_audit_event(tmp_data):
    from app import config
    from app.store import archive
    dump = write_dump("20260914T000004Z__programme-100__audit",
                      model=small_model_dict())
    engine.run_validation(dump, only_rules={"R07"})
    assert config.AUDIT_LOG.exists()
    events = [e["event"] for e in archive.read_audit()]
    assert "validated" in events
