from __future__ import annotations

import html
import json
import re
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config

FIXTURE_DATA_DIR = Path(__file__).resolve().parent / "fixtures" / "dumps"
DEMO_A = "20260101T000000Z__programme-1000__demo"
DEMO_COURSE_CODE = "DEMO-02"
SEEDED_RULE = "R06"


def _seed_actionable_findings(dumps_dir: Path) -> None:
    for vpath in dumps_dir.glob("*/validation.json"):
        report = json.loads(vpath.read_text(encoding="utf-8"))
        rule = next(r for r in report["rules"] if r["id"] == SEEDED_RULE)
        rule["findings"] += [
            {"rule_id": SEEDED_RULE, "status": "fail", "scope": "course:1102",
             "scope_name": "Demo Research Methods",
             "message": "Weights sum to 80%, not 100%.",
             "evidence": {"weights": [{"assessment": "1203", "name": "Research Report (Methods)",
                                       "assessment_weight_percent": 80.0}],
                          "no_weight": [], "sum": 80.0}},
            {"rule_id": SEEDED_RULE, "status": "warn", "scope": "course:1103",
             "scope_name": "Demo Capstone Project",
             "message": "Weights sum to 95%, not 100%.",
             "evidence": {"weights": [{"assessment": "1204", "name": "Capstone Report",
                                       "assessment_weight_percent": 95.0}],
                          "no_weight": [], "sum": 95.0}}]
        rule["status"] = "fail"
        rule["counts"] = {**rule.get("counts", {}), "fail": 1, "warn": 1}
        vpath.write_text(json.dumps(report), encoding="utf-8")


@pytest.fixture
def copy_client(tmp_path, monkeypatch):
    if not (FIXTURE_DATA_DIR / DEMO_A).is_dir():
        pytest.skip(f"demo dumps not available at {FIXTURE_DATA_DIR}")
    seeded = tmp_path / "dumps"
    shutil.copytree(FIXTURE_DATA_DIR, seeded)
    _seed_actionable_findings(seeded)
    global _ACTIVE_DUMPS
    _ACTIVE_DUMPS = seeded
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DUMPS_DIR", seeded)
    monkeypatch.setattr(config, "REPORTS_DIR", tmp_path / "reports")
    monkeypatch.setattr(config, "INDEX_DB", tmp_path / "index.sqlite")
    monkeypatch.setattr(config, "OVERRIDES_DB", tmp_path / "overrides.sqlite")
    monkeypatch.setattr(config, "AUDIT_LOG", tmp_path / "audit.jsonl")
    from app.main import app
    return TestClient(app)


_ACTIVE_DUMPS: Path = FIXTURE_DATA_DIR


def _fixture_report() -> dict:
    from app.store.archive import Dump
    from app.validation import selection
    return selection.apply(Dump(_ACTIVE_DUMPS / DEMO_A).validation())


def _findings(status: str | None = None) -> list[dict]:
    out = []
    for rule in _fixture_report()["rules"]:
        for f in rule.get("findings", []):
            if status is None or f.get("status") == status:
                out.append(f)
    return out


def _dump_label() -> str:
    prog = (_fixture_report().get("programme") or {}).get("name") or ""
    return f"{prog.strip()} — {DEMO_A}"


def test_validation_page_carries_copy_payloads(copy_client):
    from app.validation import messages
    r = copy_client.get(f"/dumps/{DEMO_A}/validation")
    assert r.status_code == 200
    page = html.unescape(r.text)

    finding = _findings("fail")[0]
    assert messages.boilerplate(finding) in page
    assert f'data-copy="copy-{finding["rule_id"]}-' in r.text
    assert ">Copy</button>" in r.text

    assert messages.copy_all(_findings(), _dump_label()) in page
    assert 'data-copy="copy-all-messages"' in r.text
    assert ">Copy all messages</button>" in r.text

    assert 'class="excl-form"' in r.text
    assert 'name="finding_key"' in r.text


def test_validation_fragment_carries_copy_payloads(copy_client):
    from app.validation import messages
    r = copy_client.get(f"/dumps/{DEMO_A}/validation",
                        headers={"HX-Request": "true"})
    assert r.status_code == 200
    assert r.text.strip().startswith("<")
    assert "<html" not in r.text
    page = html.unescape(r.text)
    finding = _findings("fail")[0]
    assert messages.boilerplate(finding) in page
    assert ">Copy</button>" in r.text
    assert 'data-copy="copy-all-messages"' in r.text
    assert messages.copy_all(_findings(), _dump_label()) in page


def test_copy_all_follows_the_status_filter(copy_client):
    from app.validation import messages
    r = copy_client.get(f"/dumps/{DEMO_A}/validation?status=fail")
    assert r.status_code == 200
    page = html.unescape(r.text)
    assert messages.copy_all(
        _findings("fail"), _dump_label(),
        "only findings with the verdict fail are listed") in page
    warn = _findings("warn")[0]
    assert messages.boilerplate(warn) not in page


def test_course_page_carries_copy_payloads(copy_client):
    from app.diff import find_course
    from app.web.views.courses import _course_copy_all
    from app.web.views.findings import _dump_year
    from app.report import courses_view
    from app.store import archive
    from app.validation import messages

    r = copy_client.get(f"/courses/{DEMO_COURSE_CODE}")
    assert r.status_code == 200
    page = html.unescape(r.text)

    finding = _findings("fail")[0]
    assert messages.boilerplate(finding) in page
    assert f'data-copy="copy-{finding["rule_id"]}-' in r.text
    assert ">Copy</button>" in r.text

    m = re.search(r'class="snap current">\s*<a href="/dumps/([^"]+)"', r.text)
    assert m, "course page does not mark its rendered snapshot"
    dump = archive.get_dump(m.group(1))
    model = dump.model()
    course = find_course(model, DEMO_COURSE_CODE)
    cv = courses_view(model, dump.validation() or {})
    findings = next(c["findings"] for c in cv["courses"]
                    if c.get("course_id") == course["id"])
    expected = _course_copy_all(findings, DEMO_COURSE_CODE, course,
                                _dump_year(dump, model))
    assert expected and expected in page
    assert 'data-copy="copy-all-course"' in r.text
    assert ">Copy all</button>" in r.text

    assert 'class="excl-form"' in r.text
