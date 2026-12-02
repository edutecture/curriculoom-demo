from __future__ import annotations

from app.store import overrides

AY = "2026-2027"
CODE = "DEMO-101"


def test_round_trip(tmp_data):
    overrides.set_override(AY, CODE, "R04", "", now="2026-07-01T00:00:00+00:00")
    assert overrides.is_excluded(AY, CODE, "R04", "") is True
    rec = overrides.get_override(AY, CODE, "R04", "")
    assert rec is not None
    assert rec["academic_year"] == AY
    assert rec["course_code"] == CODE
    assert rec["rule_id"] == "R04"
    assert rec["finding_key"] == ""
    assert rec["active"] == 1


def test_toggle_preserves_created_at(tmp_data):
    overrides.set_override(AY, CODE, "R04", "a1", active=True,
                           now="2026-07-01T00:00:00+00:00")
    created = overrides.get_override(AY, CODE, "R04", "a1")["created_at"]

    overrides.set_override(AY, CODE, "R04", "a1", active=False,
                           now="2026-07-02T00:00:00+00:00")
    assert overrides.is_excluded(AY, CODE, "R04", "a1") is False
    rec = overrides.get_override(AY, CODE, "R04", "a1")
    assert rec["created_at"] == created
    assert rec["updated_at"] == "2026-07-02T00:00:00+00:00"

    overrides.set_override(AY, CODE, "R04", "a1", active=True,
                           now="2026-07-03T00:00:00+00:00")
    assert overrides.is_excluded(AY, CODE, "R04", "a1") is True
    rec = overrides.get_override(AY, CODE, "R04", "a1")
    assert rec["created_at"] == created
    assert rec["updated_at"] == "2026-07-03T00:00:00+00:00"


def test_absent_db_is_safe(tmp_data):
    assert overrides.is_excluded(AY, CODE, "R04", "") is False
    assert overrides.get_override(AY, CODE, "R04", "") is None
    assert overrides.overrides_for(AY, CODE) == {}


def test_overrides_for_scoped_by_year_and_course(tmp_data):
    overrides.set_override(AY, CODE, "R04", "", now="t")
    overrides.set_override(AY, CODE, "R05", "Exam", now="t")
    overrides.set_override(AY, "OTHER-A", "R04", "", now="t")
    overrides.set_override("2025-2026", CODE, "R06", "", now="t")

    got = overrides.overrides_for(AY, CODE)
    assert set(got.keys()) == {("R04", ""), ("R05", "Exam")}
    assert got[("R05", "Exam")]["course_code"] == CODE


def test_prev_academic_year(tmp_data):
    assert overrides.prev_academic_year("2026-2027") == "2025-2026"
    assert overrides.prev_academic_year("2000-2001") == "1999-2000"
    assert overrides.prev_academic_year("junk") is None
    assert overrides.prev_academic_year("2026") is None
    assert overrides.prev_academic_year(None) is None


def test_previous_year_excluded(tmp_data):
    overrides.set_override("2025-2026", CODE, "R04", "", now="t")
    assert overrides.previous_year_excluded(AY, CODE, "R04", "") is True
    assert overrides.previous_year_excluded(AY, CODE, "R06", "") is False
    assert overrides.previous_year_excluded("bogus", CODE, "R04", "") is False


def test_course_level_empty_finding_key(tmp_data):
    overrides.set_override(AY, CODE, "R07", "", now="t")
    assert overrides.is_excluded(AY, CODE, "R07", "") is True
    assert ("R07", "") in overrides.overrides_for(AY, CODE)


def test_toggle_without_a_note_keeps_the_stored_note(tmp_data):
    overrides.set_override(AY, CODE, "R04", "n1", note="agreed with the reviewer")
    overrides.set_override(AY, CODE, "R04", "n1", active=False)
    overrides.set_override(AY, CODE, "R04", "n1", active=True)
    assert overrides.get_override(AY, CODE, "R04", "n1")["note"] == "agreed with the reviewer"


def test_a_new_note_replaces_and_an_empty_note_clears(tmp_data):
    overrides.set_override(AY, CODE, "R04", "n2", note="first")
    overrides.set_override(AY, CODE, "R04", "n2", note="second")
    assert overrides.get_override(AY, CODE, "R04", "n2")["note"] == "second"
    overrides.set_override(AY, CODE, "R04", "n2", note="")
    assert overrides.get_override(AY, CODE, "R04", "n2")["note"] == ""
