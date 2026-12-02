from __future__ import annotations

from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from app import config, diff, report
from app.reports.build import build
from app.reports.spec import ReportSpec, SpecError, validate_spec
from app.sources.base import Snapshot
from app.sources.ingest import UnsupportedModel, store_snapshot
from app.store import archive
from app.validation.cells import as_text
from app.validation.engine import run_validation
from app.validation.messages import boilerplate
from app.validation.rules import (r04_goals_connected_ilos as r04,
                                  r06_weight_sum as r06,
                                  r07_required_fields as r07,
                                  r12_orphan_goals as r12)
from builders import DEFS, ModelBuilder, assemble_model, catalogue_of, goals_of, ilo_row, ilos_of, order_assessments, record_of, values_of
from conftest import by_scope, long_text_body, long_text_para, run, write_dump

A = "20260101T000000Z__programme-100__a"
B = "20270101T000000Z__programme-100__b"


@pytest.fixture
def client(tmp_data):
    from app.main import app
    return TestClient(app, follow_redirects=False)


def _manifest(dump_id: str, year: str, **over) -> dict:
    return {"schema_version": 1, "dump_id": dump_id, "programme_id": "100",
            "label": "synth", "academic_year": year,
            "started_at": f"{dump_id[:4]}-01-01T00:00:00+00:00",
            "finished_at": f"{dump_id[:4]}-01-01T00:00:30+00:00",
            "status": "complete",
            "programme": {"id": "100", "name": "Test Programme"},
            "curricula": [], "counts": {}, "requests": [], "errors": [], **over}


def _pair(model_a: dict, model_b: dict) -> None:
    write_dump(A, model_a, _manifest(A, "2025-2026"))
    write_dump(B, model_b, _manifest(B, "2026-2027"))


def _required(b: ModelBuilder, field_key: str) -> None:
    catalogue_of(b.model)[DEFS[field_key][0]]["required"] = True


def test_text_in_a_document_node_is_read_as_typed():
    body = long_text_body(long_text_para("Mail <office@example.org> when a < b and c > d"))
    assert as_text(body) == "Mail <office@example.org> when a < b and c > d"
    b = ModelBuilder()
    b.course("201", "Course Alpha", course_code="DEMO-01")
    b.set_long_text("201", "workload_description", exists=True, fetched=True,
                   value=long_text_body(long_text_para("<to be announced>")))
    _required(b, "workload_description")
    assert [f.status for f in run(r07, b)] == ["pass"]


def test_markup_that_holds_only_a_space_is_an_empty_document():
    assert as_text("<p>&#160;</p>") == "" and as_text("<p>&nbsp; </p>") == ""
    assert as_text("<p>Tom &amp; Co &lt;sales&gt;</p>") == "Tom & Co <sales>"
    b = ModelBuilder()
    b.course("201", "Course Alpha", course_code="DEMO-01")
    b.set_long_text("201", "workload_description", exists=True, fetched=True,
                   value="<p>&#160;</p>")
    _required(b, "workload_description")
    assert [f.status for f in run(r07, b)] == ["warn"]


def test_r04_does_not_count_an_ilo_stored_as_null_as_a_connection():
    b = ModelBuilder()
    b.goal("99001", "A-1", "Explain", ilos=["771"])
    b.course("201", "Course Alpha", goals=["99001"], course_code="DEMO-01")
    ilos_of(b.model)["771"] = None
    (finding,) = [f for f in run(r04, b) if f.scope == "goal:99001"]
    assert finding.status == "fail" and "no longer" in finding.message


def test_r04_evidence_keeps_the_links_of_two_goals_with_one_abbreviation():
    b = ModelBuilder()
    b.ilo("771", "ILO-1", "Know")
    b.ilo("772", "ILO-2", "Apply")
    b.goal("99001", "X", "Explain", ilos=["771"])
    b.goal("99002", "X", "Apply", ilos=["772"])
    b.course("201", "Course Alpha", goals=["99001", "99002"], course_code="DEMO-01")
    finding = by_scope(run(r04, b))["course:201"]
    assert finding.evidence["couplings"] == {"X": ["ILO-1", "ILO-2"]}


def test_r05_copy_text_is_a_sentence_also_without_its_evidence():
    text = boilerplate({"rule_id": "R05", "status": "warn", "scope": "programme",
                        "scope_name": "Demo", "message": "stored", "evidence": {}})
    assert "()" not in text and ": ." not in text
    assert "several course goals share the same abbreviation or description." in text


def test_r06_does_not_say_where_the_assessments_are_when_there_are_none():
    b = ModelBuilder()
    b.course("201", "Course Alpha", course_code="DEMO-01")
    b.course("202", "Part one", parent="201", course_code="DEMO-01A")
    found = by_scope(run(r06, b))
    assert found["course:201"].status == "na"
    assert "sit in" not in found["course:201"].message
    assert "1 sub-course(s) are checked as courses" in found["course:201"].message
    assert found["course:202"].status == "manual"


def test_r12_does_not_give_a_goal_without_a_curriculum_to_another_programme():
    b = ModelBuilder()
    b.goal("99001", "A-1", "Explain")
    b.goal("99002", "A-2", "Nobody's")
    values_of(goals_of(b.model)["99002"]).pop("curriculum_ref")
    b.course("201", "Course Alpha", goals=["99001"], course_code="DEMO-01")
    b.assessment("301", "Exam", "201", weight="100", goals=["99001"])
    note = next(f for f in run(r12, b) if f.status == "manual")
    assert "no curriculum on record" in note.message
    assert "other than the snapshot's own" not in note.message
    assert note.evidence["goals_skipped_no_curriculum"] == 1
    assert note.evidence["goals_skipped_other_curricula"] == 0
    text = boilerplate({"rule_id": "R12", "status": "manual", "scope": note.scope,
                        "scope_name": note.scope_name, "message": note.message,
                        "evidence": note.evidence})
    assert "1 goal(s) that name no curriculum" in text and "other curricula" not in text


def test_r12_evidence_has_no_such_count_when_every_goal_names_a_curriculum():
    b = ModelBuilder()
    b.goal("99001", "A-1", "Explain")
    b.goal("99002", "A-2", "Left over")
    b.course("201", "Course Alpha", goals=["99001"], course_code="DEMO-01")
    b.assessment("301", "Exam", "201", weight="100", goals=["99001"])
    note = next(f for f in run(r12, b) if f.status == "manual")
    assert "goals_skipped_no_curriculum" not in note.evidence


def _two_exams(first: str, second: str, order=("301", "302")) -> dict:
    b = ModelBuilder()
    b.course("201", "Course Alpha", course_code="DEMO-01")
    b.assessment("301", "Exam", "201", weight=first)
    b.assessment("302", "Exam", "201", weight=second)
    model = b.build()
    order_assessments(model, order)
    return model


def _changed_weights(code="DEMO-01") -> list:
    return [(row["name"], row["status"],
             [(f["a_value"], f["b_value"]) for f in row["fields"] if f["changed"]])
            for row in diff.course_diff(code, A, B)["assessments_diff"]]


def test_an_exam_that_did_not_change_is_compared_with_itself(tmp_data):
    _pair(_two_exams("40", "60"), _two_exams("70", "60"))
    assert _changed_weights() == [("Exam (2)", "changed", [("40", "70")])]
    (row,) = diff.snapshot_pair_diff(A, B)["courses"]
    assert row["changes"] == 1


def test_the_pairing_of_same_named_exams_ignores_the_listing_order(tmp_data):
    _pair(_two_exams("40", "60", order=("302", "301")),
          _two_exams("70", "60"))
    assert _changed_weights() == [("Exam (2)", "changed", [("40", "70")])]


def test_a_second_exam_of_the_same_name_is_added_not_swapped_in(tmp_data):
    b = ModelBuilder()
    b.course("201", "Course Alpha", course_code="DEMO-01")
    b.assessment("301", "Exam", "201", weight="60")
    _pair(b.build(), _two_exams("40", "60"))
    assert [(name, status) for name, status, _f in _changed_weights()] == [
        ("Exam (2)", "added")]
    rows = diff.course_diff("DEMO-01", A, B)["coupling"]["assessments"]["rows"]
    assert sorted(r["label"] for r in rows) == ["Exam", "Exam (2)"]


def test_the_default_pair_reads_capture_times_as_moments():
    earlier = {"snapshot_id": "earlier", "year": "2025-2026", "programme": "P",
               "when": "2026-01-02T00:00:00+02:00"}
    later = {"snapshot_id": "later", "year": "2025-2026", "programme": "P",
             "when": "2026-01-01T23:00:00+00:00"}
    assert diff.default_diff_pair([earlier, later]) == ("earlier", "later")
    assert diff.ordered_pair(later, earlier) == ("earlier", "later")
    assert not diff.sides_reversed(earlier, later)


def _course(wording="Know the field") -> dict:
    b = ModelBuilder()
    b.ilo("771", "ILO-1", wording)
    b.goal("99001", "A-1", "Explain", ilos=["771"])
    b.course("201", "Course Alpha", goals=["99001"], course_code="DEMO-01")
    b.assessment("301", "Exam", "201", weight="100", goals=["99001"])
    return b.build()


def test_the_programme_is_named_from_the_manifest_when_the_model_names_none(tmp_data):
    unnamed = _course()
    unnamed["programme"]["name"] = ""
    _pair(_course(), unnamed)
    pair = diff.snapshot_pair_diff(A, B)
    assert pair["b"]["programme"] == "Test Programme"
    assert pair["same_programme"] is True
    doc = build(ReportSpec("diff", A, B))
    assert dict(doc.meta)["Programme"] == "Test Programme"


def test_a_snapshot_without_a_model_is_not_compared(client):
    write_dump(A, _course(), _manifest(A, "2025-2026"))
    write_dump(B, None, _manifest(B, "2026-2027"))
    with pytest.raises(ValueError, match="has no model"):
        diff.snapshot_pair_diff(A, B)
    with pytest.raises(ValueError, match="has no model"):
        diff.course_diff("DEMO-01", A, B)
    page = client.get(f"/compare?a={A}&b={B}").text
    assert "has no model" in page and "removed" not in page.split("has no model")[1][:200]
    for kind in ("diff", "checks"):
        with pytest.raises(SpecError, match="no model|no validation"):
            validate_spec(ReportSpec(kind, B, A) if kind == "diff"
                          else ReportSpec(kind, B))
    with pytest.raises(SpecError, match="has no model"):
        validate_spec(ReportSpec("diff", A, B))


def test_a_reworded_programme_ilo_shows_on_the_overview(client):
    _pair(_course(), _course(wording="Know the field and its limits"))
    pair = diff.snapshot_pair_diff(A, B)
    (row,) = pair["courses"]
    assert (row["status"], row["changes"], row["ilo_reworded"]) == ("unchanged", 0, 1)
    assert pair["ilo_reworded_courses"] == 1
    page = client.get(f"/compare?a={A}&b={B}").text
    assert "programme ILO reworded" in page
    assert "1 course keeps a connection to a programme ILO whose wording changed" in page
    doc = build(ReportSpec("diff", A, B))
    assert "1 course keeps a connection" in dict(doc.meta)["Programme ILO wording"]
    assert "whose wording changed" in doc.sections[-1].note


def test_a_report_section_with_field_rows_also_says_an_ilo_was_reworded(tmp_data):
    newer = _course(wording="Know the field and its limits")
    record_of(newer, "201")["name"] = "Course Alpha, revised"
    record_of(newer, "201")["fields"]["name"]["value"] = "Course Alpha, revised"
    _pair(_course(), newer)
    section = build(ReportSpec("diff", A, B)).sections[-1]
    assert section.rows and not section.note
    assert section.subtitle == ("1 course ILO keeps a connection to a programme "
                                "ILO whose wording changed.")


def test_an_overview_without_a_reworded_ilo_says_nothing_about_one(client):
    _pair(_course(), _course())
    assert diff.snapshot_pair_diff(A, B)["ilo_reworded_courses"] == 0
    assert "reworded" not in client.get(f"/compare?a={A}&b={B}").text
    assert "Programme ILO wording" not in dict(build(ReportSpec("diff", A, B)).meta)


def test_a_diff_report_needs_no_active_check(tmp_data, monkeypatch):
    _pair(_course(), _course(wording="Know more"))
    monkeypatch.setattr(config, "RULES", "none")
    spec = ReportSpec("diff", A, B)
    assert spec.rules == frozenset()
    validate_spec(spec)
    assert build(spec).kind == "diff"
    with pytest.raises(SpecError, match="Select at least one rule"):
        validate_spec(ReportSpec("checks", A))


def test_a_checks_report_names_the_checks_this_installation_switched_off(
        tmp_data, monkeypatch):
    monkeypatch.setattr(config, "RULES", "R06")
    dump = write_dump(A, _course(), _manifest(A, "2025-2026"))
    dump.write_validation(run_validation(dump))
    spec = ReportSpec("checks", A)
    validate_spec(spec)
    excluded = dict(build(spec).meta)["Excluded rules"]
    assert excluded.startswith("switched off in this installation: ")
    for rule_id in ("R04", "R05", "R07", "R12"):
        assert rule_id in excluded
    assert "R06" not in excluded


def test_an_ilo_stored_as_null_gets_no_csv_column_and_does_not_stop_the_index(tmp_data):
    from app.store import index
    model = _course()
    ilos_of(model)["772"] = None
    goals_of(model)["99002"] = None
    assert [c["ilo_id"] for c in report._ilo_columns(model)] == ["771"]
    write_dump(A, model, _manifest(A, "2025-2026"))
    index.rebuild()


def test_csv_ilo_heads_stay_unique_next_to_an_abbreviation_that_looks_made_up():
    model = assemble_model(ilos={i: ilo_row(i, {"abbreviation": abbr})
                                 for i, abbr in (("1", "ILO-X"), ("2", "ILO-X [3]"), ("3", "ILO-X"))})
    heads = [c["header"] for c in report._ilo_columns(model)]
    assert len(set(heads)) == 3 and heads[:2] == ["ILO-X", "ILO-X [3]"]


def test_a_model_in_no_stated_vocabulary_is_not_stored(tmp_data):
    with pytest.raises(UnsupportedModel, match="not stated"):
        store_snapshot(Snapshot(manifest={"programme_id": "100"}, model={"courses": []}))
    with pytest.raises(UnsupportedModel, match="en/1"):
        store_snapshot(Snapshot(manifest={"programme_id": "100"},
                                model={"vocabulary": "en/1", "courses": []}))
    assert archive.list_dumps() == []


def test_the_stored_event_names_the_capture_user(tmp_data):
    model = deepcopy(_course())
    dump = store_snapshot(Snapshot(
        manifest={"programme_id": "100", "academic_year": "2025-2026",
                  "source_user": {"name": "Demo Examiner"}}, model=model))
    assert dump.manifest()["vocabulary"] == archive.VOCABULARY
    (event,) = [e for e in archive.read_audit() if e["event"] == "snapshot_stored"]
    assert event["source_user"] == {"name": "Demo Examiner"}
