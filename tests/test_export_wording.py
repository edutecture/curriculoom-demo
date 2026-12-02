from __future__ import annotations

import csv
import io

import pytest
from fastapi.testclient import TestClient

from app import cli, config
from app.diff import md_escape, _md_cell
from app.validation.engine import run_validation
from app.validation.messages import copy_all
from builders import ModelBuilder
from conftest import small_model_dict, write_dump

DUMP = "20260101T000000Z__programme-100__wording"
HOSTILE = "<img src=x onerror=alert(1)> *bold* [click](http://evil.example) `tick` _em_"


def _manifest(dump_id, **extra):
    m = {"schema_version": 1, "dump_id": dump_id, "programme_id": "100",
         "label": "synth", "started_at": "2026-09-14T00:00:00+00:00",
         "finished_at": "2026-09-14T00:00:30+00:00", "status": "complete",
         "source_user": {"name": "T", "email": "t@example.org"},
         "programme": {"id": "100", "name": "Test Programme"},
         "curricula": [{"curriculum_ref": "90412"}],
         "counts": {}, "requests": [], "errors": []}
    m.update(extra)
    return m


def _validated(dump_id, *, model=None, drop=(), **manifest_extra):
    dump = write_dump(dump_id, model=model or small_model_dict(),
                      manifest=_manifest(dump_id, **manifest_extra))
    report = run_validation(dump)
    if drop:
        report["rules"] = [r for r in report["rules"] if r["id"] not in drop]
        report["rules_run_ids"] = [i for i in report["rules_run_ids"] if i not in drop]
    dump.write_validation(report)
    return dump


@pytest.fixture
def client(tmp_data):
    from app.main import app
    return TestClient(app)


def _csv(r):
    return list(csv.reader(io.StringIO(r.text)))


def test_copy_all_complete_with_no_findings_keeps_the_positive_sentence():
    assert "all checks came back positive" in copy_all([], "L", "complete")
    assert "all checks came back positive" in copy_all([], "L")


def test_copy_all_partial_never_claims_all_checks_positive():
    text = copy_all([], "L", "partial: R06 not run")
    assert "all checks came back positive" not in text
    assert "partial: R06 not run" in text and "not complete" in text


def test_copy_all_with_no_selection_says_nothing_was_reviewed():
    text = copy_all([], "L", "none selected")
    assert "all checks came back positive" not in text
    assert "nothing was reviewed" in text


def test_copy_all_with_findings_notes_a_partial_review():
    f = {"rule_id": "R06", "status": "warn", "scope": "course:1",
         "scope_name": "C", "message": "m", "evidence": {}}
    text = copy_all([f], "L", "partial: scope semester 1 - 1 of 2 courses")
    assert "this overview is partial" in text


def test_validation_page_copy_payload_carries_the_partial_state(client, tmp_data):
    _validated(DUMP, drop={"R06"})
    html = client.get(f"/dumps/{DUMP}/validation?status=pass").text
    assert "all checks came back positive" not in html


def test_findings_csv_with_no_selection_has_one_no_data_row(client, tmp_data, monkeypatch):
    _validated(DUMP)
    monkeypatch.setattr(config, "RULES", "none")
    rows = _csv(client.get(f"/dumps/{DUMP}/findings.csv"))
    assert len(rows) == 2
    head, row = rows
    cell = dict(zip(head, row))
    assert cell["status"] == "no-data" and cell["scope"] == ""
    assert cell["message"] == "no checks were run or selected"
    assert cell["coverage"] == "none selected"


def test_findings_csv_partial_with_empty_filter_has_one_no_data_row(client, tmp_data):
    _validated(DUMP, drop={"R06"})
    rows = _csv(client.get(f"/dumps/{DUMP}/findings.csv?status=error"))
    cell = dict(zip(*rows))
    assert len(rows) == 2 and cell["status"] == "no-data"
    assert cell["message"] == "partial: R06 not run"
    assert cell["coverage"] == "partial: R06 not run"


def test_findings_csv_complete_with_empty_filter_stays_header_only(client, tmp_data):
    _validated(DUMP)
    assert len(_csv(client.get(f"/dumps/{DUMP}/findings.csv?status=error"))) == 1


def test_not_run_notice_on_courses_dumps_and_dump_detail(client, tmp_data):
    _validated(DUMP, drop={"R06"})
    for path in ("/courses", "/dumps", f"/dumps/{DUMP}"):
        text = client.get(path).text
        assert "selected check has not been run" in text, path
        assert "R06" in text, path


def test_no_not_run_notice_when_every_check_ran(client, tmp_data):
    _validated(DUMP)
    for path in ("/courses", "/dumps", f"/dumps/{DUMP}"):
        assert "not been run" not in client.get(path).text, path


@pytest.mark.parametrize("name", ["ilo-coverage.csv", "assessments-per-ilo.csv"])
def test_ilo_exports_carry_the_scope_header(client, tmp_data, name):
    _validated(DUMP, scope={"semester": "Semester 1", "block": ""},
               counts={"courses_in_scope": 1, "courses_overall": 2})
    r = client.get(f"/dumps/{DUMP}/{name}")
    assert r.status_code == 200
    assert "semester 1" in r.headers["X-Snapshot-Scope"]


@pytest.mark.parametrize("name", ["ilo-coverage.csv", "assessments-per-ilo.csv"])
def test_ilo_exports_have_no_scope_header_when_complete(client, tmp_data, name):
    _validated(DUMP)
    assert "X-Snapshot-Scope" not in client.get(f"/dumps/{DUMP}/{name}").headers


@pytest.mark.parametrize("name", ["ilo-coverage.csv", "assessments-per-ilo.csv"])
def test_ilo_exports_refuse_unfinished_snapshots(client, tmp_data, name):
    write_dump(DUMP, model=small_model_dict(), manifest=_manifest(DUMP, status="running"))
    assert client.get(f"/dumps/{DUMP}/{name}").status_code == 409
    half = "20260102T000000Z__programme-100__half"
    d = write_dump(half, model=small_model_dict())
    (d.path / "manifest.json").write_text('{"status": "comp', encoding="utf-8")
    assert client.get(f"/dumps/{half}/{name}").status_code == 409


def test_cli_validate_with_no_checks_selected_exits_3(tmp_data, monkeypatch, capsys):
    write_dump(DUMP, model=small_model_dict(), manifest=_manifest(DUMP))
    monkeypatch.setattr(config, "RULES", "none")
    assert cli.main(["validate", DUMP]) == 3
    assert "no checks are selected" in capsys.readouterr().err


def test_md_escape_neutralises_markup():
    out = md_escape(HOSTILE)
    for ch in "<>[]*`":
        assert out.count(ch) == out.count("\\" + ch), ch
    assert "\\_em\\_" in out and "\\[click\\]" in out


@pytest.mark.parametrize("text,expected", [
    ("# heading", "\\# heading"), ("> quote", "\\> quote"), ("- item", "\\- item"),
    ("1. first", "1\\. first"), ("a|b", "a\\|b"), ("a\nb", "a b"),
    ("snake_case_word", "snake_case_word"), ("a\\|b", "a\\\\\\|b"),
])
def test_md_escape_cases(text, expected):
    assert md_escape(text) == expected


def test_md_escape_keeps_dump_ids_readable():
    assert md_escape("20260101T000000Z__programme-1__demo") == "20260101T000000Z__programme-1__demo"
    assert md_escape("_lead") == "\\_lead" and md_escape("trail_") == "trail\\_"


def test_md_cell_keeps_the_dash_for_empty_values():
    assert _md_cell("") == "—" and _md_cell(None) == "—"


def test_actions_md_escapes_hostile_course_names(client, tmp_data):
    b = ModelBuilder()
    b.course("201", HOSTILE, course_code="DEMO-91")
    b.assessment("301", HOSTILE, "201", weight="30")
    _validated(DUMP, model=b.build())
    md = client.get(f"/dumps/{DUMP}/actions.md?status=").text
    assert "DEMO-91" in md
    assert "\\<img" in md and "\\[click\\]" in md and "\\*bold\\*" in md
    assert "(<img" not in md and " <img" not in md.replace("\\<img", "")


def test_course_diff_markdown_escapes_hostile_names():
    from app import diff
    side = {"snapshot_id": "a`b", "when": "w", "year": "<y>", "present": True,
            "label": "*OLD*", "programme": "[p](x)"}
    out = diff.to_markdown({
        "code": "C<1>", "a": side, "b": dict(side, label="NEW"),
        "fields": [{"name": "<f>", "a_value": "x", "b_value": "y", "changed": True}],
        "added_fields": ["f`1"], "removed_fields": [],
        "assessments_diff": [{"name": "# A", "status": "added", "fields": []}]})
    assert "<f>" not in out and "<y>" not in out and "C<1>" not in out
    assert "[p](x)" not in out and "*OLD*" not in out and "\\*OLD\\*" in out


def test_default_hosts_are_loopback_only(client, monkeypatch):
    monkeypatch.setattr(config, "ALLOWED_HOSTS", config.parse_allowed_hosts(""))
    assert config.ALLOWED_HOSTS == ("localhost", "127.0.0.1", "[::1]")
    for host in ("localhost", "localhost:8000", "127.0.0.1:8010", "[::1]:8000", "[::1]"):
        assert client.get("/api/v1/health", headers={"Host": host}).status_code == 200, host
    for host in ("rebind.example", "rebind.example:8000", "127.0.0.1.evil.example"):
        assert client.get("/api/v1/health", headers={"Host": host}).status_code == 400, host


def test_the_health_check_answers_under_any_host(client, monkeypatch):
    monkeypatch.setattr(config, "ALLOWED_HOSTS", ("demo.example",))
    assert client.get("/healthz", headers={"Host": "localhost:8000"}).status_code == 200
    assert client.get("/", headers={"Host": "localhost:8000"}).status_code == 400


def test_what_follows_the_host_name_must_be_a_port(client, monkeypatch):
    monkeypatch.setattr(config, "ALLOWED_HOSTS", config.parse_allowed_hosts(""))
    for host in ("localhost:1@evil.example", "127.0.0.1:anything", "localhost:"):
        assert client.get("/", headers={"Host": host}).status_code == 400, host


def test_a_default_port_on_one_side_is_still_the_same_origin(client, monkeypatch):
    monkeypatch.setattr(config, "ALLOWED_HOSTS", ("demo.example",))
    for host, origin, status in (
            ("demo.example:443", "https://demo.example", 303),
            ("demo.example", "https://demo.example:443", 303),
            ("demo.example:80", "http://demo.example", 303),
            ("demo.example:443", "http://demo.example", 403),
            ("demo.example:8443", "https://demo.example", 403),
            ("Demo.Example", "https://demo.example", 303)):
        r = client.post("/index/rebuild", headers={"Host": host, "Origin": origin},
                        follow_redirects=False)
        assert r.status_code == status, (host, origin)


def test_rebinding_host_cannot_post_by_default(client, monkeypatch):
    monkeypatch.setattr(config, "ALLOWED_HOSTS", config.parse_allowed_hosts(""))
    r = client.post("/index/rebuild", headers={"Host": "rebind.example",
                                               "Origin": "http://rebind.example"})
    assert r.status_code == 400


def test_star_disables_the_host_check(client, monkeypatch):
    monkeypatch.setattr(config, "ALLOWED_HOSTS", config.parse_allowed_hosts(" * "))
    assert client.get("/api/v1/health", headers={"Host": "anything.example"}).status_code == 200


def test_configured_hosts_replace_the_default(client, monkeypatch):
    monkeypatch.setattr(config, "ALLOWED_HOSTS",
                        config.parse_allowed_hosts("Curr.Example, localhost"))
    assert client.get("/api/v1/health", headers={"Host": "curr.example:8443"}).status_code == 200
    assert client.get("/api/v1/health", headers={"Host": "127.0.0.1"}).status_code == 400


def test_allowed_hosts_rejects_other_hosts(client, monkeypatch):
    monkeypatch.setattr(config, "ALLOWED_HOSTS", ("good.example", "localhost:8000"))
    assert client.get("/api/v1/health", headers={"Host": "evil.example"}).status_code == 400
    assert client.get("/api/v1/health", headers={"Host": "good.example"}).status_code == 200
    assert client.get("/api/v1/health", headers={"Host": "good.example:8010"}).status_code == 200
    assert client.get("/api/v1/health", headers={"Host": "localhost:8000"}).status_code == 200
    assert client.get("/api/v1/health", headers={"Host": "localhost:9"}).status_code == 400
