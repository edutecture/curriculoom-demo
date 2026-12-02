from __future__ import annotations

import pytest
from builders import ModelBuilder, record_of
from conftest import flagged_model_dict, small_model_dict, write_dump
from fastapi.testclient import TestClient
from test_review_regressions_comparison import A, B, _manifest

from app import config


def test_a_non_ascii_flash_signature_is_ignored_not_a_crash(client):
    assert client.get("/?sig=%C3%A9&msg=x").status_code == 200
    assert client.get("/?sig=%C3%A9&msg=x&t=1").status_code == 200
    assert client.get("/?sig=abc&msg=x&t=%C2%B2").status_code == 200


@pytest.fixture
def client(tmp_data):
    from app.main import app
    return TestClient(app, follow_redirects=False)


def test_a_flash_message_is_shown_on_its_own_page_and_only_for_a_while(client, monkeypatch):
    from app.web import templating
    location = client.post("/index/rebuild", headers={"referer": "/dumps"}).headers["location"]
    assert location.startswith("/dumps?msg=")
    assert "Index rebuilt" in client.get(location).text
    assert "Index rebuilt" not in client.get(location.replace("/dumps?", "/courses?")).text
    real = templating.time.time
    monkeypatch.setattr(templating.time, "time", lambda: real() + templating._FLASH_TTL_SECONDS + 1)
    assert "Index rebuilt" not in client.get(location).text


def test_a_refused_snapshot_id_is_not_echoed_into_the_banner(client):
    r = client.post("/dumps/Your%20session%20expired%20-%20sign%20in%20at%20evil.example/validate")
    assert r.status_code == 303 and "evil.example" not in r.headers["location"]


def test_an_origin_that_is_not_a_url_is_refused(client):
    r = client.post("/index/rebuild", headers={"Origin": "http://[::1"})
    assert r.status_code == 403


def test_api_errors_from_the_router_use_the_envelope(client):
    for method, path, status in (("get", "/api/v1/nope", 404),
                                 ("delete", "/api/v1/dumps", 405)):
        r = getattr(client, method)(path)
        assert r.status_code == status
        assert r.json()["ok"] is False and r.json()["error"]["status"] == status


def test_pages_are_not_cacheable_with_or_without_a_login(client, monkeypatch):
    assert client.get("/").headers["cache-control"] == "no-store"
    monkeypatch.setattr(config, "UI_PASSWORD", "s3cret")
    r = client.get("/", auth=("reviewer", "s3cret"))
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert "cache-control" not in client.get("/healthz").headers


def test_an_empty_path_setting_counts_as_unset(monkeypatch):
    monkeypatch.setenv("CURRICULOOM_REPORTS", "")
    assert config._env_path("REPORTS", config.DATA_DIR / "reports") == \
        config.DATA_DIR / "reports"


def test_a_setting_that_is_not_a_number_refuses_to_start_in_one_line(monkeypatch):
    monkeypatch.setenv("CURRICULOOM_MAX_BODY_BYTES", "abc")
    with pytest.raises(SystemExit) as exc:
        config._env_int("MAX_BODY_BYTES", 1)
    assert "CURRICULOOM_MAX_BODY_BYTES" in str(exc.value)


def test_the_ok_box_is_not_offered_on_a_pass(client):
    from app.validation.engine import run_validation
    dump = write_dump(A, small_model_dict(), _manifest(A, "2025-2026"))
    dump.write_validation(run_validation(dump))
    from app.web.views.findings import _ack_offered
    assert not _ack_offered("pass", False) and not _ack_offered("na", False)
    assert _ack_offered("warn", False) and _ack_offered("pass", True)
    page = client.get(f"/dumps/{A}/validation?status=pass").text
    assert 'name="finding_key"' not in page


def test_a_course_page_shows_the_programme_level_result_of_a_silent_check(client):
    from app.validation.engine import run_validation
    dump = write_dump(A, small_model_dict(), _manifest(A, "2025-2026"))
    dump.write_validation(run_validation(dump))
    page = client.get("/courses/DEMO-01").text
    assert "never looked here" not in page
    assert "reports for the programme as a whole" in page


def _validated(dump_id: str, model: dict, year: str):
    from app.validation.engine import run_validation
    dump = write_dump(dump_id, model, _manifest(dump_id, year))
    dump.write_validation(run_validation(dump))
    return dump


def _ack(client, dump_id: str, code: str, rule: str = "R06", key: str = "",
         active: str = "1"):
    return client.post(f"/dumps/{dump_id}/overrides", data={
        "rule_id": rule, "course_code": code, "finding_key": key, "active": active})


def test_a_pass_cannot_be_acknowledged_but_an_acknowledgement_can_be_cleared(client):
    from app.store import overrides
    _validated(A, small_model_dict(), "2025-2026")
    assert _ack(client, A, "DEMO-01").status_code == 400
    assert not overrides.is_excluded("2025-2026", "DEMO-01", "R06", "")
    overrides.set_override("2025-2026", "DEMO-01", "R06", "")
    assert _ack(client, A, "DEMO-01", active="0").status_code == 303
    assert not overrides.is_excluded("2025-2026", "DEMO-01", "R06", "")


def test_the_audit_log_keeps_what_was_acknowledged(client):
    from app.store import archive
    _validated(A, flagged_model_dict(), "2025-2026")
    assert _ack(client, A, "DEMO-01").status_code == 303
    (event,) = [e for e in archive.read_audit() if e.get("event") == "override_set"]
    detail = event["detail"]
    assert detail["dump_id"] == A and detail["status"] == "warn"
    assert "sum to 90%" in detail["message"]


def test_acknowledgement_changes_are_capped_per_hour(client, monkeypatch):
    from app.web.views import findings
    from app.store import archive
    _validated(A, flagged_model_dict(), "2025-2026")
    monkeypatch.setattr(findings, "_ACK_CHANGES", [])
    monkeypatch.setattr(config, "MAX_ACK_CHANGES_PER_HOUR", 2)
    assert _ack(client, A, "DEMO-01").status_code == 303
    assert _ack(client, A, "DEMO-01", active="0").status_code == 303
    refused = _ack(client, A, "DEMO-01")
    assert refused.status_code == 429 and "CURRICULOOM_MAX_ACK_CHANGES_PER_HOUR" in refused.text
    assert len([e for e in archive.read_audit() if e.get("event") == "override_set"]) == 2
    monkeypatch.setattr(config, "MAX_ACK_CHANGES_PER_HOUR", 0)
    assert _ack(client, A, "DEMO-01").status_code == 303


def test_a_course_code_with_blanks_around_it_is_one_key_everywhere(client):
    model = flagged_model_dict()
    record_of(model, "201")["fields"]["course_code"]["value"] = "DEMO-01 "
    _validated(A, model, "2025-2026")
    page = client.get(f"/dumps/{A}/validation").text
    assert 'name="course_code" value="DEMO-01"' in page
    assert 'value="DEMO-01 "' not in page
    assert _ack(client, A, "DEMO-01").status_code == 303
    import csv
    import io
    rows = list(csv.DictReader(io.StringIO(client.get(f"/dumps/{A}/findings.csv").text)))
    (row,) = [r for r in rows if r["course_code"] == "DEMO-01" and r["rule_id"] == "R06"]
    assert row["acknowledged"] == "yes"


def _shared_goal_model() -> dict:
    b = ModelBuilder()
    b.goal("99001", "SHARED-G1", "Explain")
    b.course("201", "Course Alpha", goals=["99001"], course_code="DEMO-01")
    b.course("202", "Course Beta", goals=["99001"], course_code="DEMO-02")
    return b.build()


def test_a_finding_two_courses_share_shows_for_which_of_them_it_is_acknowledged(client):
    _validated(A, _shared_goal_model(), "2025-2026")
    key = "goal:SHARED-G1 — Explain"
    assert _ack(client, A, "DEMO-02", rule="R04", key=key).status_code == 303
    page = client.get(f"/dumps/{A}/validation").text
    assert "OK for 1 of 2 courses (DEMO-02)" in page
    import csv
    import io
    rows = list(csv.DictReader(io.StringIO(client.get(f"/dumps/{A}/findings.csv").text)))
    (row,) = [r for r in rows if r["rule_id"] == "R04" and r["status"] == "fail"]
    assert row["acknowledged"] == "partly (DEMO-02)"
    actions = client.get(f"/dumps/{A}/actions.md").text
    assert "- [ ] **R04**" in actions
    assert "shared by DEMO-01, DEMO-02; acknowledged as OK for DEMO-02 only" in actions
    assert _ack(client, A, "DEMO-01", rule="R04", key=key).status_code == 303
    assert "OK for 2 of 2 courses" in client.get(f"/dumps/{A}/validation").text
    assert "- [x] **R04**" in client.get(f"/dumps/{A}/actions.md").text


def test_last_years_acknowledgement_is_found_when_the_code_changed_case(client):
    from app.store import overrides
    overrides.set_override("2025-2026", "DEMO-01", "R06", "")
    model = flagged_model_dict()
    record_of(model, "201")["fields"]["course_code"]["value"] = "demo-01"
    _validated(B, model, "2026-2027")
    assert overrides.overrides_for("2025-2026", "demo-01") == {}
    assert ("R06", "") in overrides.overrides_for("2025-2026", " demo-01", any_case=True)
    assert 'title="acknowledged last year"' in client.get("/courses/demo-01").text


def test_a_year_label_that_spans_more_than_a_year_has_no_previous_year():
    from app.store import overrides
    assert overrides.prev_academic_year("2026-2040") is None
    assert overrides.prev_academic_year("2026-2027") == "2025-2026"


def test_copy_all_of_a_filtered_page_does_not_read_as_all_clear(client):
    _validated(A, flagged_model_dict(), "2025-2026")
    passes = client.get(f"/dumps/{A}/validation?status=pass").text
    assert 'id="copy-all-messages"' not in passes
    assert "did not flag any deficiencies" not in passes
    warns = client.get(f"/dumps/{A}/validation?status=warn").text
    assert "only findings with the verdict warn are listed" in warns
    assert "only findings with the verdict" not in client.get(f"/dumps/{A}/validation").text


def test_every_refusal_under_the_api_uses_the_envelope(client, monkeypatch):
    def is_envelope(r, status):
        body = r.json()
        return r.status_code == status and body["ok"] is False \
            and body["error"]["status"] == status
    monkeypatch.setattr(config, "ALLOWED_HOSTS", ("testserver",))
    assert is_envelope(client.get("/api/v1/health", headers={"Host": "evil.example"}), 400)
    assert is_envelope(client.post("/api/v1/health",
                                   headers={"Origin": "http://evil.example"}), 403)
    monkeypatch.setattr(config, "MAX_BODY_BYTES", 10)
    assert is_envelope(client.post("/api/v1/health", content=b"x" * 50), 413)
    r = client.get("/", headers={"Host": "evil.example"})
    assert r.status_code == 400 and r.text == "Invalid host header."


def test_a_crash_under_the_api_uses_the_envelope(tmp_data, monkeypatch):
    from app import api
    from app.main import app
    monkeypatch.setattr(api.archive, "list_dumps", lambda: 1 / 0)
    r = TestClient(app, raise_server_exceptions=False).get("/api/v1/health")
    assert r.status_code == 500
    assert r.json() == {"ok": False, "error": {"status": 500,
                                               "message": "Internal Server Error"}}


def test_the_cli_does_not_exit_clean_when_a_check_could_not_be_run(tmp_data, monkeypatch, capsys):
    from app import cli
    from app.validation.rules import r06_weight_sum
    _validated(A, small_model_dict(), "2025-2026")
    assert cli.main(["validate", A]) == 0
    monkeypatch.setattr(r06_weight_sum, "run", lambda ctx: 1 / 0)
    assert cli.main(["validate", A]) == 2
    assert '"error": 1' in capsys.readouterr().out
