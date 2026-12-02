from __future__ import annotations

import json

import pytest

from app.reports.spec import (ALL_RULES, VERDICTS, ReportSpec,
                              SpecError, validate_spec)
from app.validation.engine import STATUSES


def _snapshot(tmp_path, monkeypatch, dump_id="20260101T000000Z__programme-1000__x",
              status="complete", validated=True):
    from app import config
    dumps = tmp_path / "dumps"
    d = dumps / dump_id
    (d / "raw").mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps({"status": status}))
    from app.store.archive import VOCABULARY
    (d / "model.json").write_text(json.dumps(
        {"vocabulary": VOCABULARY, "courses": {}}))
    if validated:
        (d / "validation.json").write_text(
            json.dumps({"schema_version": 2, "rules": [], "summary": {},
                        "rules_run_ids": sorted(ALL_RULES)}))
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DUMPS_DIR", dumps)
    return dump_id


def test_default_rules_follow_the_rule_modules_declaration():
    from app.reports.spec import default_rules
    from app.validation import selection
    from app.validation.engine import discover_rules
    declared_off = {m.RULE["id"] for m in discover_rules()
                    if m.RULE.get("default_in_reports") is False}
    assert "R12" in declared_off
    assert default_rules() == ALL_RULES - declared_off
    assert ALL_RULES == frozenset(selection.available_ids())


def test_verdicts_match_the_engine_status_vocabulary_exactly():
    assert VERDICTS == frozenset(STATUSES)


def test_a_spec_selecting_only_error_validates(tmp_path, monkeypatch):
    dump_id = _snapshot(tmp_path, monkeypatch)
    validate_spec(ReportSpec(kind="checks", snapshot_a=dump_id,
                             include_verdicts=frozenset({"error"})))


def test_a_valid_checks_spec_passes(tmp_path, monkeypatch):
    dump_id = _snapshot(tmp_path, monkeypatch)
    validate_spec(ReportSpec(kind="checks", snapshot_a=dump_id))


def test_unknown_snapshot_is_refused_by_name(tmp_path, monkeypatch):
    _snapshot(tmp_path, monkeypatch)
    with pytest.raises(SpecError) as e:
        validate_spec(ReportSpec(kind="checks", snapshot_a="nope"))
    assert "nope" in str(e.value)


def test_unvalidated_snapshot_is_refused(tmp_path, monkeypatch):
    dump_id = _snapshot(tmp_path, monkeypatch, validated=False)
    with pytest.raises(SpecError) as e:
        validate_spec(ReportSpec(kind="checks", snapshot_a=dump_id))
    assert dump_id in str(e.value)
    assert "validation.json" in str(e.value)


def test_partial_snapshot_is_refused(tmp_path, monkeypatch):
    dump_id = _snapshot(tmp_path, monkeypatch, status="paused")
    with pytest.raises(SpecError) as e:
        validate_spec(ReportSpec(kind="checks", snapshot_a=dump_id))
    assert "paused" in str(e.value)
    assert dump_id in str(e.value)


def test_diff_requires_a_second_snapshot(tmp_path, monkeypatch):
    dump_id = _snapshot(tmp_path, monkeypatch)
    with pytest.raises(SpecError) as e:
        validate_spec(ReportSpec(kind="diff", snapshot_a=dump_id))
    assert "two snapshots" in str(e.value)


def test_a_diff_spec_validates_both_sides(tmp_path, monkeypatch):
    a = _snapshot(tmp_path, monkeypatch, dump_id="20260101T000000Z__programme-1000__a")
    b = _snapshot(tmp_path, monkeypatch, dump_id="20270101T000000Z__programme-1000__b",
                  validated=False)
    validate_spec(ReportSpec(kind="diff", snapshot_a=a, snapshot_b=b))


def test_a_diff_refuses_a_partial_b_side_by_name(tmp_path, monkeypatch):
    a = _snapshot(tmp_path, monkeypatch, dump_id="20260101T000000Z__programme-1000__a")
    b = _snapshot(tmp_path, monkeypatch, dump_id="20270101T000000Z__programme-1000__b",
                  status="paused")
    with pytest.raises(SpecError) as e:
        validate_spec(ReportSpec(kind="diff", snapshot_a=a, snapshot_b=b))
    assert "paused" in str(e.value)
    assert b in str(e.value)


def test_unknown_kind_is_refused(tmp_path, monkeypatch):
    dump_id = _snapshot(tmp_path, monkeypatch)
    with pytest.raises(SpecError) as e:
        validate_spec(ReportSpec(kind="summary", snapshot_a=dump_id))
    assert "summary" in str(e.value)


def test_unknown_rule_id_is_refused(tmp_path, monkeypatch):
    dump_id = _snapshot(tmp_path, monkeypatch)
    with pytest.raises(SpecError) as e:
        validate_spec(ReportSpec(kind="checks", snapshot_a=dump_id,
                                 rules=frozenset({"R99"})))
    assert "R99" in str(e.value)


def test_empty_rule_selection_is_refused(tmp_path, monkeypatch):
    dump_id = _snapshot(tmp_path, monkeypatch)
    with pytest.raises(SpecError) as e:
        validate_spec(ReportSpec(kind="checks", snapshot_a=dump_id,
                                 rules=frozenset()))
    assert "rule" in str(e.value).lower()


def test_unknown_page_size_is_refused(tmp_path, monkeypatch):
    dump_id = _snapshot(tmp_path, monkeypatch)
    with pytest.raises(SpecError) as e:
        validate_spec(ReportSpec(kind="checks", snapshot_a=dump_id,
                                 page_size="poster"))
    assert "poster" in str(e.value)


def test_the_spec_is_frozen():
    spec = ReportSpec(kind="checks", snapshot_a="x")
    with pytest.raises(Exception):
        spec.kind = "diff"   # type: ignore[misc]


def test_duplicate_course_codes_collapse_in_order():
    spec = ReportSpec(kind="checks", snapshot_a="x",
                      course_codes=("B", "A", "B", "C", "A"))
    assert spec.course_codes == ("B", "A", "C")


def test_too_many_course_codes_are_refused(tmp_path, monkeypatch):
    from app.reports.spec import MAX_COURSE_CODES
    dump = _snapshot(tmp_path, monkeypatch)
    codes = tuple(f"C-{i}" for i in range(MAX_COURSE_CODES + 1))
    with pytest.raises(SpecError, match="Too many courses"):
        validate_spec(ReportSpec(kind="checks", snapshot_a=dump, course_codes=codes))
    ok = ReportSpec(kind="checks", snapshot_a=dump, course_codes=codes[:-1])
    validate_spec(ok)


def test_an_over_long_course_code_is_refused(tmp_path, monkeypatch):
    from app.reports.spec import MAX_COURSE_CODE_LEN
    dump = _snapshot(tmp_path, monkeypatch)
    with pytest.raises(SpecError, match="too long"):
        validate_spec(ReportSpec(kind="checks", snapshot_a=dump,
                                 course_codes=("x" * (MAX_COURSE_CODE_LEN + 1),)))
    validate_spec(ReportSpec(kind="checks", snapshot_a=dump,
                             course_codes=("x" * MAX_COURSE_CODE_LEN,)))


@pytest.mark.parametrize("code", ["‮RTL", "DEMO‏-01", "DEMO\x00",
                                  "DEMO\n01", "DEMO⁦-01"])
def test_a_course_code_with_unprintable_characters_is_refused(code):
    from app.reports.spec import check_course_codes
    with pytest.raises(SpecError, match="cannot be printed"):
        check_course_codes([code])


def test_ordinary_course_codes_still_pass():
    from app.reports.spec import check_course_codes
    check_course_codes(["DEMO-01", "demo 02", "ΜΑΘ-101", "Kurs_ä/3"])
