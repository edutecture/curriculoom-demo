from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from conftest import flagged_model_dict, small_model_dict, write_dump
from app.store import overrides
from app.validation.engine import run_validation
from builders import record_of


@pytest.fixture
def client(tmp_data):
    from app.main import app
    return TestClient(app)


def _manifest(ay: str) -> dict:
    return {
        "schema_version": 1, "dump_id": "x", "programme_id": "100", "label": "synth",
        "started_at": "2026-09-14T00:00:00+00:00",
        "finished_at": "2026-09-14T00:00:30+00:00", "status": "complete",
        "source_user": {"name": "Test User", "email": "t@example.org"},
        "academic_year": ay,
        "programme": {"id": "100", "name": "Test Programme"},
        "curricula": [{"curriculum_ref": "90412"}],
        "counts": {}, "requests": [], "errors": [],
    }


def _validated_dump(dump_id: str, ay: str):
    dump = write_dump(dump_id, model=flagged_model_dict(), manifest=_manifest(ay))
    dump.write_validation(run_validation(dump))
    return dump


def test_validation_page_has_exclusion_columns(client):
    model = small_model_dict()
    record_of(model, "303")["fields"]["assessment_weight_percent"]["value"] = "40"
    dump = write_dump("20261001T000000Z__programme-100__d", model=model,
                      manifest=_manifest("2026-2027"))
    dump.write_validation(run_validation(dump))
    r = client.get("/dumps/20261001T000000Z__programme-100__d/validation")
    assert r.status_code == 200
    assert "OK?" in r.text and "Prev" in r.text
    assert 'name="course_code"' in r.text


def test_toggle_sets_and_clears_override(client, tmp_data):
    dump_id = "20261001T000000Z__programme-100__d"
    _validated_dump(dump_id, "2026-2027")
    key = dict(rule_id="R06", course_code="DEMO-01", finding_key="")

    assert overrides.is_excluded("2026-2027", "DEMO-01", "R06", "") is False
    r = client.post(f"/dumps/{dump_id}/overrides",
                    data={**key, "active": "1", "next": f"/dumps/{dump_id}/validation"},
                    follow_redirects=False)
    assert r.status_code == 303
    assert overrides.is_excluded("2026-2027", "DEMO-01", "R06", "") is True

    r = client.post(f"/dumps/{dump_id}/overrides",
                    data={**key, "active": "0", "next": f"/dumps/{dump_id}/validation"},
                    follow_redirects=False)
    assert r.status_code == 303
    assert overrides.is_excluded("2026-2027", "DEMO-01", "R06", "") is False


def test_excluded_finding_marks_the_row(client, tmp_data):
    dump_id = "20261001T000000Z__programme-100__d"
    _validated_dump(dump_id, "2026-2027")
    overrides.set_override("2026-2027", "DEMO-01", "R06", "", active=True)
    r = client.get(f"/dumps/{dump_id}/validation")
    assert "excluded-row" in r.text


def test_previous_year_column_reflects_last_years_acknowledgement(client, tmp_data):
    overrides.set_override("2025-2026", "DEMO-01", "R06", "", active=True)
    dump_id = "20261001T000000Z__programme-100__d"
    _validated_dump(dump_id, "2026-2027")
    from app.web.views.findings import _report_vm
    from app.store import archive
    vm = _report_vm(archive.get_dump(dump_id))
    r06 = next(r for r in vm["rules"] if r["id"] == "R06")
    first = next(f for f in r06["findings"] if f["course_code"] == "DEMO-01")
    assert first["prev_excluded"] is True
    assert first["excluded"] is False


def test_override_post_rejects_cross_origin(client):
    dump_id = "20261001T000000Z__programme-100__d"
    _validated_dump(dump_id, "2026-2027")
    r = client.post(f"/dumps/{dump_id}/overrides",
                    data={"rule_id": "R06", "course_code": "DEMO-01", "finding_key": "",
                          "active": "1"},
                    headers={"origin": "http://evil.example", "host": "testserver"},
                    follow_redirects=False)
    assert r.status_code == 403


def test_finding_key_derivation():
    from app.findings import finding_key as _finding_key
    assert _finding_key({"scope": "course:201", "scope_name": "Course Alpha"}) == ""
    assert _finding_key({"scope": "programme", "scope_name": "P"}) == ""
    assert _finding_key({"scope": "assessment:301", "scope_name": "Exam Alpha"}) == "assessment:Exam Alpha"
    assert _finding_key({"scope": "goal:99001", "scope_name": "A-1"}) == "goal:A-1"


def _post(client, dump_id, **data):
    form = {"rule_id": "R06", "course_code": "DEMO-01", "finding_key": "", **data}
    return client.post(f"/dumps/{dump_id}/overrides", data=form, follow_redirects=False)


def test_a_note_given_with_the_ok_is_saved_and_shown_everywhere(client, tmp_data):
    import csv
    import io
    dump_id = "20261001T000000Z__programme-100__d"
    _validated_dump(dump_id, "2026-2027")
    assert _post(client, dump_id, active="1",
                 note="  agreed with the\texamination board  ").status_code == 303
    row = overrides.get_override("2026-2027", "DEMO-01", "R06", "")
    assert row["active"] == 1 and row["note"] == "agreed with the examination board"
    for page in (f"/dumps/{dump_id}/validation", "/courses/DEMO-01"):
        assert 'value="agreed with the examination board"' in client.get(page).text
    rows = list(csv.DictReader(io.StringIO(client.get(f"/dumps/{dump_id}/findings.csv").text)))
    (ack,) = [r for r in rows if r["acknowledged"] == "yes"]
    assert ack["acknowledgement_note"] == "agreed with the examination board"
    assert "acknowledged as OK: agreed with the examination board" in client.get(
        f"/dumps/{dump_id}/actions.md?status=warn").text


def test_the_note_can_be_changed_and_emptied_without_touching_the_ok(client, tmp_data):
    dump_id = "20261001T000000Z__programme-100__d"
    _validated_dump(dump_id, "2026-2027")
    assert _post(client, dump_id, save_note="1", note="x").status_code == 400
    assert _post(client, dump_id, active="1", note="first").status_code == 303
    assert _post(client, dump_id, active="0", note="first").status_code == 303
    row = overrides.get_override("2026-2027", "DEMO-01", "R06", "")
    assert row["active"] == 0 and row["note"] == "first"
    assert 'value="first"' not in client.get("/courses/DEMO-01").text
    assert _post(client, dump_id, active="1").status_code == 303
    row = overrides.get_override("2026-2027", "DEMO-01", "R06", "")
    assert row["active"] == 1 and row["note"] == ""
    assert _post(client, dump_id, save_note="1", active="0", note="second").status_code == 303
    row = overrides.get_override("2026-2027", "DEMO-01", "R06", "")
    assert row["active"] == 1 and row["note"] == "second"
    assert _post(client, dump_id, save_note="1", active="0", note="").status_code == 303
    row = overrides.get_override("2026-2027", "DEMO-01", "R06", "")
    assert row["active"] == 1 and row["note"] == ""


def test_a_note_is_bounded_and_printable(client, tmp_data):
    dump_id = "20261001T000000Z__programme-100__d"
    _validated_dump(dump_id, "2026-2027")
    assert _post(client, dump_id, active="1", note="n" * 301).status_code == 400
    assert _post(client, dump_id, active="1", note="right‮left").status_code == 400
    assert overrides.is_excluded("2026-2027", "DEMO-01", "R06", "") is False


def test_the_note_is_in_the_audit_log_and_in_the_checks_report(client, tmp_data):
    from app.reports import build, render_md
    from app.reports.spec import ReportSpec
    from app.store import archive
    from app.validation import selection
    dump_id = "20261001T000000Z__programme-100__d"
    _validated_dump(dump_id, "2026-2027")
    assert _post(client, dump_id, active="1", note="see minutes of 3 March").status_code == 303
    (event,) = [e for e in archive.read_audit() if e.get("event") == "override_set"]
    assert event["detail"]["note"] == "see minutes of 3 March"
    doc = build.build(ReportSpec(kind="checks", snapshot_a=dump_id,
                                 rules=frozenset(selection.selected_ids())))
    assert "_(acknowledged: see minutes of 3 March)_" in render_md.render(doc)


def test_enter_in_the_reason_field_does_not_tick_the_box(client, tmp_data):
    dump_id = "20261001T000000Z__programme-100__d"
    _validated_dump(dump_id, "2026-2027")
    for page in (f"/dumps/{dump_id}/validation", "/courses/DEMO-01"):
        text = client.get(page).text
        assert "data-no-enter-submit" in text and "Save note" not in text
    assert _post(client, dump_id, active="1", note="agreed").status_code == 303
    for page in (f"/dumps/{dump_id}/validation", "/courses/DEMO-01"):
        text = client.get(page).text
        assert 'value="agreed"' in text and "Save note" in text
        field = text[text.index('value="agreed"'):].split(">", 1)[0]
        assert "data-no-enter-submit" not in field
    script = client.get("/static/forms.js").text
    assert "data-no-enter-submit" in script and "preventDefault" in script


def test_record_link_names_only_a_record_of_the_scope_kind():
    from app.findings import record_link
    kinds = {"201": "course", "301": "assessment", "9": "year"}
    assert record_link("course:201", kinds) == ("201", "course")
    assert record_link("assessment:301", kinds) == ("301", "assessment")
    assert record_link("record:9", kinds) == ("9", "year")
    assert record_link("goal:201", kinds) == ("", "")
    assert record_link("course:999", kinds) == ("", "")
    assert record_link("programme", kinds) == ("", "")
