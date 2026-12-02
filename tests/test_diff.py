from __future__ import annotations

import pytest

from app import diff
from builders import DEFS, ModelBuilder, catalogue_of, curricula_of, make_cell, record_of
from conftest import write_dump


def test_find_course_is_case_insensitive_on_course_code():
    b = ModelBuilder()
    b.course("201", "Course Alpha", course_code="DEMO-99")
    model = b.build()
    assert diff.find_course(model, "demo-99")["id"] == "201"
    assert diff.find_course(model, "DEMO-99")["id"] == "201"
    assert diff.find_course(model, "  Demo-99 ")["id"] == "201"
    assert diff.find_course(model, "nope") is None
    assert diff.find_course(model, "") is None


def _snapshot_model(*, block, exam_weight, extra_assessment=False) -> dict:
    b = ModelBuilder()
    b.course("201", "Course Alpha", course_code="DEMO-99", block=[block])
    b.assessment("301", "Exam", "201", weight=exam_weight,
                 implementation="Individual", mandatory="Yes")
    b.assessment("302", "Project", "201", weight="60",
                 implementation="Group", mandatory="Yes")
    if extra_assessment:
        b.assessment("303", "Quiz", "201", weight="30",
                     implementation="Individual", mandatory="No")
    return b.build()


SNAP_A = "20260101T000000Z__programme-100__a"
SNAP_B = "20260201T000000Z__programme-100__b"


def test_changed_weight_and_added_assessment_are_detected(tmp_data):
    write_dump(SNAP_A, model=_snapshot_model(block="Block 1", exam_weight="40"))
    write_dump(SNAP_B, model=_snapshot_model(block="Block 2", exam_weight="70",
                                             extra_assessment=True))
    d = diff.course_diff("DEMO-99", SNAP_A, SNAP_B)

    block_field = next(f for f in d["fields"] if f["field_key"] == "teaching_block")
    assert block_field["changed"] is True
    assert block_field["a_value"] == "Block 1"
    assert block_field["b_value"] == "Block 2"

    adiff = {a["name"]: a for a in d["assessments_diff"]}
    assert adiff["Exam"]["status"] == "changed"
    assessment_weight_percent = next(f for f in adiff["Exam"]["fields"] if f["field"] == "weight %")
    assert assessment_weight_percent["a_value"] == "40" and assessment_weight_percent["b_value"] == "70"
    assert assessment_weight_percent["changed"] is True
    assert adiff["Quiz"]["status"] == "added"
    assert "Project" not in adiff


def test_to_markdown_contains_code_and_a_changed_row(tmp_data):
    write_dump(SNAP_A, model=_snapshot_model(block="Block 1", exam_weight="40"))
    write_dump(SNAP_B, model=_snapshot_model(block="Block 2", exam_weight="70",
                                             extra_assessment=True))
    d = diff.course_diff("DEMO-99", SNAP_A, SNAP_B)
    md = diff.to_markdown(d)
    assert "# Course diff — DEMO-99" in md
    assert "Changed fields" in md
    assert "Block 1" in md and "Block 2" in md
    assert "Quiz" in md and "added" in md
    assert "1 field(s) changed." in md


def test_course_present_on_one_side_only(tmp_data):
    write_dump(SNAP_A, model=_snapshot_model(block="Block 1", exam_weight="40"))
    other = ModelBuilder()
    other.course("201", "Course Other", course_code="ZZ00")
    write_dump(SNAP_B, model=other.build())

    d = diff.course_diff("DEMO-99", SNAP_A, SNAP_B)
    assert d["a"]["present"] is True
    assert d["b"]["present"] is False
    assert d["b"]["course_id"] is None
    assert d["removed_fields"] and d["added_fields"] == []

    md = diff.to_markdown(d)
    assert "missing from snapshot" in md
    assert "**B**" in md


def test_unknown_snapshot_raises_value_error(tmp_data):
    write_dump(SNAP_A, model=_snapshot_model(block="Block 1", exam_weight="40"))
    with pytest.raises(ValueError, match="unknown snapshot"):
        diff.course_diff("DEMO-99", SNAP_A, "20990101T000000Z__programme-1__nope")


def test_snapshot_year_resolves_curriculum_and_degrades():
    b = ModelBuilder()
    b.course("201", "Course Alpha", course_code="DEMO-01")
    model = b.build()
    assert diff.snapshot_year(model) == "DS26"
    model["programme"]["curricula"] = []
    assert diff.snapshot_year(model) == ""


def test_course_diff_surfaces_academic_year_of_each_side(tmp_data):
    ma = _snapshot_model(block="Block 1", exam_weight="40")
    curricula_of(ma)["90412"]["abbreviation"] = "DS26"
    mb = _snapshot_model(block="Block 1", exam_weight="50")
    curricula_of(mb)["90412"]["abbreviation"] = "DS27"
    write_dump(SNAP_A, model=ma)
    write_dump(SNAP_B, model=mb)

    d = diff.course_diff("DEMO-99", SNAP_A, SNAP_B)
    assert d["a"]["year"] == "DS26"
    assert d["b"]["year"] == "DS27"
    md = diff.to_markdown(d)
    assert "Year / curriculum" in md and "DS26" in md and "DS27" in md


def _manifest_with_ay(ay: str, dump_id: str) -> dict:
    return {
        "schema_version": 1, "dump_id": dump_id, "programme_id": "100", "label": "synth",
        "academic_year": ay,
        "started_at": "2026-09-14T00:00:00+00:00",
        "finished_at": "2026-09-14T00:00:30+00:00", "status": "complete",
        "source_user": {"name": "T", "email": "t@example.org"},
        "programme": {"id": "100", "name": "Test Programme"},
        "curricula": [{"curriculum_ref": "90412"}],
        "counts": {}, "requests": [], "errors": [],
    }


def test_dump_academic_year_prefers_manifest_over_curriculum(tmp_data):
    from app.store import archive
    m = _snapshot_model(block="Block 1", exam_weight="40")
    write_dump(SNAP_A, model=m, manifest=_manifest_with_ay("2024-2025", SNAP_A))
    dump = archive.get_dump(SNAP_A)
    assert diff.dump_academic_year(dump, m) == "2024-2025"
    snaps = diff.snapshots_with_course("DEMO-99")
    assert snaps and snaps[0]["year"] == "2024-2025"


def test_dump_academic_year_falls_back_to_curriculum_when_manifest_has_none(tmp_data):
    from app.store import archive
    m = _snapshot_model(block="Block 1", exam_weight="40")
    write_dump(SNAP_A, model=m)
    dump = archive.get_dump(SNAP_A)
    assert diff.dump_academic_year(dump, m) == "DS26"


def test_snapshot_pair_diff_classifies_changed_added_removed(tmp_data):
    write_dump(SNAP_A, model=_snapshot_model(block="Block 1", exam_weight="40"))
    write_dump(SNAP_B, model=_snapshot_model(block="Block 2", exam_weight="70",
                                             extra_assessment=True))
    pair = diff.snapshot_pair_diff(SNAP_A, SNAP_B)
    row = {c["code"]: c for c in pair["courses"]}
    assert row["DEMO-99"]["status"] == "changed"
    assert row["DEMO-99"]["changes"] >= 1
    assert pair["summary"]["changed"] == 1
    assert pair["same_programme"] is True


def test_snapshot_pair_diff_added_and_removed_courses(tmp_data):
    write_dump(SNAP_A, model=_snapshot_model(block="Block 1", exam_weight="40"))
    other = ModelBuilder()
    other.course("201", "Course Other", course_code="ZZ00")
    write_dump(SNAP_B, model=other.build())
    pair = diff.snapshot_pair_diff(SNAP_A, SNAP_B)
    status = {c["code"]: c["status"] for c in pair["courses"]}
    assert status["DEMO-99"] == "removed"
    assert status["ZZ00"] == "added"
    assert pair["summary"]["removed"] == 1 and pair["summary"]["added"] == 1


def test_snapshot_pair_diff_unknown_snapshot_raises(tmp_data):
    write_dump(SNAP_A, model=_snapshot_model(block="Block 1", exam_weight="40"))
    with pytest.raises(ValueError, match="unknown snapshot"):
        diff.snapshot_pair_diff(SNAP_A, "20990101T000000Z__programme-1__nope")


def test_snapshots_with_course_lists_only_dumps_that_have_it(tmp_data):
    write_dump(SNAP_A, model=_snapshot_model(block="Block 1", exam_weight="40"))
    write_dump(SNAP_B, model=_snapshot_model(block="Block 2", exam_weight="70"))
    other = ModelBuilder()
    other.course("201", "Course Other", course_code="ZZ00")
    write_dump("20260301T000000Z__programme-100__c", model=other.build())

    snaps = diff.snapshots_with_course("DEMO-99")
    ids = [s["snapshot_id"] for s in snaps]
    assert set(ids) == {SNAP_A, SNAP_B}
    assert ids == sorted(ids, reverse=True)
    assert diff.snapshots_with_course("ZZ00") == [
        {"snapshot_id": "20260301T000000Z__programme-100__c",
         "when": "2026-09-14T00:00:00+00:00", "programme": "Test Programme",
         "year": "DS26"}]


CELL_NAME = "Course owner(s)"
COORD_ID, COORD_LABEL = DEFS["coordinators"][:2]


def _cell_named_course_model() -> dict:
    b = ModelBuilder()
    b.course("201", "Course Alpha", course_code="DEMO-99")
    model = b.build()
    record_of(model, "201")["fields"]["coordinators"] = make_cell(COORD_ID, CELL_NAME, "short-text")
    return model


def test_field_display_name_prefers_the_definition_name():
    from app.validation.context import ModelContext
    ctx = ModelContext(_cell_named_course_model())
    record = ctx.record("201")
    assert diff.field_display_name(ctx, record, "coordinators") == \
        COORD_LABEL


def test_field_display_name_falls_back_to_cell_name_on_unknown_defid():
    from app.validation.context import ModelContext
    model = _cell_named_course_model()
    del catalogue_of(model)[COORD_ID]
    ctx = ModelContext(model)
    assert diff.field_display_name(ctx, ctx.record("201"), "coordinators") == CELL_NAME


def test_field_display_name_falls_back_to_field_key():
    from app.validation.context import ModelContext
    model = _cell_named_course_model()
    del catalogue_of(model)[COORD_ID]
    record_of(model, "201")["fields"]["coordinators"].pop("name")
    ctx = ModelContext(model)
    assert diff.field_display_name(ctx, ctx.record("201"), "coordinators") == \
        "coordinators"


def test_field_display_name_never_raises_on_missing_ctx_or_definitions():
    from app.validation.context import ModelContext
    assert diff.field_display_name(None, None, "coordinators") == "coordinators"
    model = _cell_named_course_model()
    model.pop("field_catalogue", None)
    ctx = ModelContext(model)
    assert diff.field_display_name(ctx, ctx.record("201"), "coordinators") == CELL_NAME
    assert diff.field_display_name(ctx, None, "coordinators") == "coordinators"


def test_course_diff_definition_label_when_cells_carry_their_own_name(tmp_data):
    a = _cell_named_course_model()
    record_of(a, "201")["fields"]["coordinators"]["value"] = "Alice Smith"
    b = _cell_named_course_model()
    record_of(b, "201")["fields"]["coordinators"]["value"] = "Carol Jones"
    write_dump(SNAP_A, model=a)
    write_dump(SNAP_B, model=b)
    d = diff.course_diff("DEMO-99", SNAP_A, SNAP_B)
    row = next(f for f in d["fields"] if f["field_key"] == "coordinators")
    assert row["changed"] is True
    assert row["name"] == COORD_LABEL
    assert CELL_NAME not in diff.to_markdown(d)


def _linked_course(*, code="C-1", ilo="771", weights=("60", "40")) -> dict:
    b = ModelBuilder()
    b.ilo("771", "ILO-1", "one")
    b.ilo("772", "ILO-2", "two")
    b.goal("99001", "C-1-G1", "Explain things", ilos=[ilo])
    b.course("201", "Course One", goals=["99001"], course_code=code)
    b.assessment("301", "Exam", "201", weight=weights[0], goals=["99001"])
    b.assessment("302", "Paper", "201", weight=weights[1], goals=["99001"])
    return b.build()


def test_pair_summary_counts_a_goal_relinked_to_another_ilo(tmp_data):
    write_dump(SNAP_A, model=_linked_course(ilo="771"))
    write_dump(SNAP_B, model=_linked_course(ilo="772"))
    (row,) = diff.snapshot_pair_diff(SNAP_A, SNAP_B)["courses"]
    assert (row["status"], row["changes"]) == ("changed", 1)
    assert diff.course_diff("C-1", SNAP_A, SNAP_B)["ilo_coupling"]["counts"]["changed"] == 1


def test_a_code_that_only_changes_case_is_still_the_same_course(tmp_data):
    write_dump(SNAP_A, model=_linked_course(code="C-1"))
    write_dump(SNAP_B, model=_linked_course(code="c-1"))
    (row,) = diff.snapshot_pair_diff(SNAP_A, SNAP_B)["courses"]
    assert (row["code"], row["status"], row["changes"]) == ("c-1", "changed", 1)
    d = diff.course_diff("C-1", SNAP_A, SNAP_B)
    assert d["a"]["present"] and d["b"]["present"]
    assert [f["field_key"] for f in d["fields"] if f["changed"]] == ["course_code"]


def test_two_courses_with_one_code_are_read_the_same_way_everywhere(tmp_data):
    def model(second_name: str) -> dict:
        b = ModelBuilder()
        b.course("201", "First C-1", course_code="C-1")
        b.course("202", second_name, course_code="C-1")
        return b.build()

    write_dump(SNAP_A, model=model("Second C-1"))
    write_dump(SNAP_B, model=model("Second C-1 renamed"))
    (row,) = diff.snapshot_pair_diff(SNAP_A, SNAP_B)["courses"]
    assert (row["name"], row["status"]) == ("First C-1", "unchanged")
    d = diff.course_diff("C-1", SNAP_A, SNAP_B)
    assert d["a"]["name"] == d["b"]["name"] == "First C-1"
    assert not [f for f in d["fields"] if f["changed"]]


def test_a_second_assessment_with_the_same_name_is_compared_too(tmp_data):
    def model(second_exam_weight: str) -> dict:
        b = ModelBuilder()
        b.course("201", "Course One", course_code="C-1")
        b.assessment("301", "Exam", "201", weight="30")
        b.assessment("302", "Paper", "201", weight="40")
        b.assessment("303", "Exam", "201", weight=second_exam_weight)
        return b.build()

    write_dump(SNAP_A, model=model("30"))
    write_dump(SNAP_B, model=model("50"))
    (changed,) = diff.course_diff("C-1", SNAP_A, SNAP_B)["assessments_diff"]
    assert (changed["name"], changed["status"]) == ("Exam (2)", "changed")
    weight = next(f for f in changed["fields"] if f["field"] == "weight %")
    assert (weight["a_value"], weight["b_value"]) == ("30", "50")
    (row,) = diff.snapshot_pair_diff(SNAP_A, SNAP_B)["courses"]
    assert (row["status"], row["changes"]) == ("changed", 1)


@pytest.mark.parametrize("raw, want", [
    ("~~old~~ new", "\\~\\~old\\~\\~ new"),
    ("R&amp;D", "R\\&amp;D"),
])
def test_md_escape_keeps_tildes_and_ampersands_literal(raw, want):
    assert diff.md_escape(raw) == want

