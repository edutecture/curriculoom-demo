from __future__ import annotations

import json
import re

import pytest
from fastapi.testclient import TestClient

from app import cli, config
from app.store import archive, overrides
from app.ui import jobs
from app.validation.engine import run_validation
from conftest import flagged_model_dict, small_model_dict, write_dump

TOKEN = "scoped-token"
ID = "20260301T000000Z__programme-100__scoped"
OK = "20260302T000000Z__programme-100__full"


def _manifest(dump_id, status="complete", **extra):
    m = {"schema_version": 1, "dump_id": dump_id, "programme_id": "100", "label": "synth",
         "started_at": "2026-09-14T00:00:00+00:00",
         "finished_at": "2026-09-14T00:00:30+00:00", "status": status,
         "academic_year": "2026-2027", "programme": {"id": "100", "name": "P"},
         "counts": {}, "requests": [], "errors": []}
    m.update(extra)
    return m


@pytest.fixture
def client(tmp_data, monkeypatch):
    monkeypatch.setattr(config, "API_TOKEN", TOKEN)
    from app.main import app
    return TestClient(app)


def _scoped():
    return write_dump(ID, small_model_dict(), _manifest(
        ID, scope={"semester": "Semester 1", "block": ""},
        counts={"courses_in_scope": 1, "courses_overall": 2}))


def test_scope_note_shows_on_dashboard_dumps_and_courses(client):
    _scoped()
    for path in ("/", "/dumps", "/courses"):
        text = client.get(path).text
        assert "1 of 2 courses" in text, path
        assert "semester 1" in text.lower(), path


def test_snapshot_detail_shows_the_nested_scope_and_its_note(client):
    write_dump(ID, small_model_dict(), _manifest(
        ID, scope={"semester": "Semester 1", "block": "Block 2",
                   "note": "Only the courses of this block."},
        counts={"courses_in_scope": 1, "courses_overall": 2}))
    text = client.get(f"/dumps/{ID}").text
    assert '<span class="tag">Semester 1</span>' in text
    assert '<span class="tag">Block 2</span>' in text
    assert "1/2 courses" in text and "Only the courses of this block." in text
    assert "whole academic year" not in text


def test_snapshot_detail_of_a_whole_year_capture(client):
    write_dump(OK, small_model_dict(), _manifest(OK, scope={"semester": "", "block": ""}))
    assert "whole academic year" in client.get(f"/dumps/{OK}").text


def test_complete_capture_shows_no_scope_note(client):
    write_dump(OK, small_model_dict(), _manifest(OK))
    for path in ("/", "/dumps", "/courses"):
        assert "scope-narrowed" not in client.get(path).text, path
        assert "Scope:" not in client.get(path).text, path


def test_a_scope_label_outside_latin_1_does_not_break_the_downloads(client):
    dump = write_dump(ID, small_model_dict(), _manifest(
        ID, scope={"semester": "Semester 1 – Autumn", "block": ""},
        counts={"courses_in_scope": 1, "courses_overall": 2}))
    dump.write_validation(run_validation(dump))
    for name in ("findings.csv", "actions.md", "ilo-coverage.csv",
                 "assessments-per-ilo.csv"):
        r = client.get(f"/dumps/{ID}/{name}")
        assert r.status_code == 200, name
        header = r.headers["x-snapshot-scope"]
        assert header.isascii() and "%E2%80%93" in header, name


def test_api_summary_carries_scope(client):
    _scoped()
    r = client.get(f"/api/v1/dumps/{ID}/validation",
                   headers={"Authorization": f"Bearer {TOKEN}"})
    assert r.status_code == 200
    summary = r.json()["data"]["summary"]
    assert summary["scope_narrowed"] is True
    assert "1 of 2 courses" in summary["scope"]


def test_api_summary_of_a_complete_capture_has_no_scope(client):
    write_dump(OK, small_model_dict(), _manifest(OK))
    r = client.get(f"/api/v1/dumps/{OK}/validation",
                   headers={"Authorization": f"Bearer {TOKEN}"})
    assert "scope_narrowed" not in r.json()["data"]["summary"]


def test_cli_validate_prints_scope(tmp_data, capsys):
    _scoped()
    cli.main(["validate", ID])
    out = json.loads(capsys.readouterr().out)
    assert out["scope_narrowed"] is True and "1 of 2 courses" in out["scope"]


@pytest.mark.parametrize("status", ["running", "paused", "in_progress", None])
def test_validate_button_refuses_incomplete(client, status):
    manifest = _manifest(ID)
    if status is None:
        manifest.pop("status")
    else:
        manifest["status"] = status
    dump = write_dump(ID, small_model_dict(), manifest)
    r = client.post(f"/dumps/{ID}/validate", follow_redirects=False)
    assert r.status_code == 303 and "not%20complete" in r.headers["location"]
    assert not (dump.path / "validation.json").exists()


@pytest.mark.parametrize("status", ["running", "paused", None])
def test_cli_validate_refuses_incomplete(tmp_data, capsys, status):
    manifest = _manifest(ID)
    if status is None:
        manifest.pop("status")
    else:
        manifest["status"] = status
    dump = write_dump(ID, small_model_dict(), manifest)
    assert cli.main(["validate", ID]) == 2
    assert "not complete" in capsys.readouterr().err
    assert not (dump.path / "validation.json").exists()


def test_unsupported_snapshot_is_refused_politely(client, capsys, monkeypatch):
    from app import extensions
    monkeypatch.setattr(extensions, "vocabulary_adapter", lambda: None)
    model = small_model_dict()
    model.pop("vocabulary", None)
    dump = write_dump(ID, model, _manifest(ID))
    r = client.post(f"/dumps/{ID}/validate", follow_redirects=False)
    assert r.status_code == 303 and "not%20supported" in r.headers["location"]
    assert cli.main(["validate", ID]) == 2
    assert "not supported by this installation" in capsys.readouterr().err
    assert not (dump.path / "validation.json").exists()


def test_complete_snapshot_still_validates(client):
    dump = write_dump(OK, small_model_dict(), _manifest(OK))
    r = client.post(f"/dumps/{OK}/validate", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("/validation")
    assert (dump.path / "validation.json").exists()


def _stored_report_with_all_checks(dump, monkeypatch):
    monkeypatch.setattr(config, "RULES", "")
    dump.write_validation(run_validation(dump))
    return (dump.path / "validation.json").read_bytes()


def test_no_checks_selected_web_run_keeps_the_stored_report(client, monkeypatch):
    dump = write_dump(OK, small_model_dict(), _manifest(OK))
    stored = _stored_report_with_all_checks(dump, monkeypatch)
    monkeypatch.setattr(config, "RULES", "none")
    r = client.post(f"/dumps/{OK}/validate", follow_redirects=True)
    assert "No checks are selected" in r.text
    assert (dump.path / "validation.json").read_bytes() == stored


def test_no_checks_selected_job_keeps_the_stored_report(tmp_data, monkeypatch):
    dump = write_dump(OK, small_model_dict(), _manifest(OK))
    stored = _stored_report_with_all_checks(dump, monkeypatch)
    monkeypatch.setattr(config, "RULES", "none")

    class _Job:
        def __init__(self):
            self.said = []

        def say(self, line):
            self.said.append(line)

    job = _Job()
    jobs._validate_defensively(job, dump)
    assert (dump.path / "validation.json").read_bytes() == stored
    assert any("No checks are selected" in line for line in job.said)


def test_run_button_is_disabled_with_a_reason_when_no_checks_selected(client, monkeypatch):
    write_dump(OK, small_model_dict(), _manifest(OK))
    monkeypatch.setattr(config, "RULES", "none")
    r = client.get(f"/dumps/{OK}")
    assert re.search(r"<button[^>]*disabled[^>]*>\s*Run validation", r.text)
    assert "CURRICULOOM_RULES=none" in r.text


def test_run_button_is_enabled_when_checks_are_selected(client, monkeypatch):
    write_dump(OK, small_model_dict(), _manifest(OK))
    monkeypatch.setattr(config, "RULES", "")
    r = client.get(f"/dumps/{OK}")
    assert not re.search(r"<button[^>]*disabled", r.text)


def test_overlong_dump_id_is_a_404_not_a_500(client):
    assert archive.get_dump("x" * 500) is None
    assert client.get("/dumps/" + "x" * 500).status_code == 404


def _post_override(client, **data):
    form = {"rule_id": "R06", "course_code": "DEMO-01", "finding_key": "",
            "active": "1", "next": f"/dumps/{OK}/validation", **data}
    return client.post(f"/dumps/{OK}/overrides", data=form, follow_redirects=False)


def test_override_rejects_unknown_rule_and_long_inputs(client):
    dump = write_dump(OK, flagged_model_dict(), _manifest(OK))
    dump.write_validation(run_validation(dump))
    assert _post_override(client, rule_id="R99").status_code == 400
    assert _post_override(client, finding_key="k" * 201).status_code == 400
    assert _post_override(client, course_code="c" * 81).status_code == 400
    assert not overrides.is_excluded("2026-2027", "DEMO-01", "R06", "")
    assert _post_override(client).status_code == 303
    assert overrides.is_excluded("2026-2027", "DEMO-01", "R06", "")


def test_override_is_only_accepted_for_a_finding_the_snapshot_has(client):
    dump = write_dump(OK, small_model_dict(), _manifest(OK))
    dump.write_validation(run_validation(dump))
    for junk in ({"course_code": "NO-SUCH-COURSE"},
                 {"finding_key": "assessment:Nothing by this name"},
                 {"course_code": "demo-01"}):
        r = _post_override(client, **junk)
        assert r.status_code == 400 and "no such finding" in r.text
    assert overrides.overrides_for("2026-2027", "NO-SUCH-COURSE") == {}
    assert overrides.overrides_for("2026-2027", "demo-01") == {}


def test_override_needs_a_validated_snapshot(client):
    write_dump(OK, small_model_dict(), _manifest(OK))
    assert _post_override(client).status_code == 400


def test_override_store_caps_the_note(tmp_data):
    with pytest.raises(ValueError):
        overrides.set_override("2026-2027", "DEMO-01", "R06", "", note="n" * 501)


def test_job_cap_check_and_register_is_atomic(monkeypatch):
    monkeypatch.setattr(jobs, "_jobs", {})
    for i in range(jobs.MAX_RUNNING_JOBS):
        jobs._register_capped(jobs.Job(id=f"j{i}", kind="dump", title="t"))
    with pytest.raises(jobs.SnapshotCapacityError):
        jobs._register_capped(jobs.Job(id="over", kind="dump", title="t"))
    assert "over" not in jobs._jobs
