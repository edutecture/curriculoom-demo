from __future__ import annotations

import csv
import io
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config
from app.store import archive
from app.validation.engine import run_validation
from builders import DEFS

PROJECT_ROOT = Path(__file__).resolve().parents[1]
FIXTURE_DATA_DIR = PROJECT_ROOT / "tests" / "fixtures"
FIXTURE_DUMP_ID = "20260101T000000Z__programme-1000__demo"
FIXTURE_DUMP_ID_Y2 = "20270101T000000Z__programme-1000__demo"
FIXTURE_DUMP_DIR = FIXTURE_DATA_DIR / "dumps" / FIXTURE_DUMP_ID
FIXTURE_DUMP_DIR_Y2 = FIXTURE_DATA_DIR / "dumps" / FIXTURE_DUMP_ID_Y2
DEMO_PROGRAMME_NAME = "Demo Master Programme"
DEMO_COURSE_ID = "1101"
DEMO_COURSE_CODE = "DEMO-01"


@pytest.fixture
def demo_data(tmp_path, monkeypatch):
    if not FIXTURE_DUMP_DIR.is_dir():
        pytest.skip(f"demo dump not available at {FIXTURE_DUMP_DIR}")
    monkeypatch.setattr(config, "DATA_DIR", FIXTURE_DATA_DIR)
    monkeypatch.setattr(config, "DUMPS_DIR", FIXTURE_DATA_DIR / "dumps")
    monkeypatch.setattr(config, "INDEX_DB", tmp_path / "index.sqlite")
    monkeypatch.setattr(config, "AUDIT_LOG", tmp_path / "audit.jsonl")
    return FIXTURE_DATA_DIR


@pytest.fixture
def demo_client(demo_data):
    from app.main import app
    return TestClient(app)


def test_run_validation_on_demo_dump(demo_data):
    dump = archive.get_dump(FIXTURE_DUMP_ID)
    assert dump is not None
    report = run_validation(dump)
    n = len(report["rules"])
    assert report["summary"]["rules_run"] == n
    from app.validation import selection
    assert {r["id"] for r in report["rules"]} == set(selection.selected_ids())
    assert all(r.get("group") in ("reviewer", "consistency") for r in report["rules"])
    assert report["summary"]["findings"] > 0


def test_demo_dumps_list_shows_demo_dump(demo_client):
    r = demo_client.get("/dumps")
    assert r.status_code == 200
    assert FIXTURE_DUMP_ID in r.text


def test_demo_dump_detail(demo_client):
    r = demo_client.get(f"/dumps/{FIXTURE_DUMP_ID}")
    assert r.status_code == 200
    assert DEMO_PROGRAMME_NAME in r.text


def test_demo_course_page_contains_tooltip(demo_client):
    r = demo_client.get(f"/dumps/{FIXTURE_DUMP_ID}/courses/{DEMO_COURSE_ID}")
    assert r.status_code == 200
    assert DEFS["course_code"][4] in r.text


def test_record_pages_live_under_their_kind(demo_client):
    base = f"/dumps/{FIXTURE_DUMP_ID}"
    assert demo_client.get(f"{base}/assessments/1201").status_code == 200
    assert demo_client.get(f"{base}/assessments/{DEMO_COURSE_ID}").status_code == 404
    assert demo_client.get(f"{base}/outline/{DEMO_COURSE_ID}").status_code == 404
    assert demo_client.get(f"{base}/items/{DEMO_COURSE_ID}").status_code == 404
    r = demo_client.get(f"{base}/courses/{DEMO_COURSE_ID}")
    assert f'href="{base}/assessments/' in r.text


def test_record_url_names_the_section_by_kind():
    from app.web.application import record_url
    assert record_url("d", "course", 1) == "/dumps/d/courses/1"
    assert record_url("d", "assessment", "2") == "/dumps/d/assessments/2"
    for other in ("programme", "year", "block", "", None):
        assert record_url("d", other, 3) == "/dumps/d/outline/3"


def test_demo_validation_page_lists_the_rules_in_force(demo_client):
    r = demo_client.get(f"/dumps/{FIXTURE_DUMP_ID}/validation")
    assert r.status_code == 200
    from app.validation import selection
    for rid in selection.selected_ids():
        assert rid in r.text


def test_dashboard_with_demo_data(demo_client):
    r = demo_client.get("/")
    assert r.status_code == 200


def test_demo_course_index_shows_both_years_for_repeat_code(demo_client):
    r = demo_client.get("/courses")
    assert r.status_code == 200
    assert DEMO_COURSE_CODE in r.text
    assert "DS27" in r.text


def test_demo_course_page_lists_both_year_snapshots(demo_client):
    r = demo_client.get(f"/courses/{DEMO_COURSE_CODE}")
    assert r.status_code == 200
    assert FIXTURE_DUMP_ID in r.text and FIXTURE_DUMP_ID_Y2 in r.text
    assert "DS26" in r.text and "DS27" in r.text


def test_demo_year_over_year_diff_shows_year_and_change(demo_client):
    r = demo_client.get(f"/courses/{DEMO_COURSE_CODE}/diff",
                        params={"a": FIXTURE_DUMP_ID, "b": FIXTURE_DUMP_ID_Y2})
    assert r.status_code == 200
    assert "DS26" in r.text and "DS27" in r.text
    assert "Year / curriculum" in r.text
    md = demo_client.get(f"/courses/{DEMO_COURSE_CODE}/diff.md",
                         params={"a": FIXTURE_DUMP_ID, "b": FIXTURE_DUMP_ID_Y2})
    assert md.status_code == 200
    assert "DS26" in md.text and "DS27" in md.text


def test_demo_compare_picker_lists_both_snapshots(demo_client):
    r = demo_client.get("/compare")
    assert r.status_code == 200
    assert FIXTURE_DUMP_ID in r.text and FIXTURE_DUMP_ID_Y2 in r.text


def test_demo_compare_two_snapshots_shows_course_summary(demo_client):
    r = demo_client.get("/compare",
                        params={"a": FIXTURE_DUMP_ID, "b": FIXTURE_DUMP_ID_Y2})
    assert r.status_code == 200
    assert DEMO_COURSE_CODE in r.text
    assert f"/courses/{DEMO_COURSE_CODE}/diff?a={FIXTURE_DUMP_ID}&b={FIXTURE_DUMP_ID_Y2}" in r.text
    assert "DS26" in r.text and "DS27" in r.text


def _zip_names(content: bytes) -> list[str]:
    return zipfile.ZipFile(io.BytesIO(content)).namelist()


def test_demo_export_single_snapshot_zip(demo_client):
    r = demo_client.get(f"/dumps/{FIXTURE_DUMP_ID}/export.zip")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/zip"
    names = _zip_names(r.content)
    for want in ("manifest.json", "model.json", "validation.json"):
        assert f"{FIXTURE_DUMP_ID}/{want}" in names


def test_demo_export_all_zip_contains_both_snapshots(demo_client):
    r = demo_client.get("/dumps/export.zip")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/zip"
    names = _zip_names(r.content)
    assert any(n.startswith(f"{FIXTURE_DUMP_ID}/") for n in names)
    assert any(n.startswith(f"{FIXTURE_DUMP_ID_Y2}/") for n in names)


def _csv_rows(content: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(content)))


def test_demo_assessments_per_ilo_csv(demo_client):
    r = demo_client.get(f"/dumps/{FIXTURE_DUMP_ID}/assessments-per-ilo.csv")
    assert r.status_code == 200
    assert r.headers["content-type"] == "text/csv; charset=utf-8"
    assert r.headers["content-disposition"] == (
        f'attachment; filename="assessments-per-ilo-{FIXTURE_DUMP_ID}.csv"')
    rows = _csv_rows(r.text)
    assert rows == [
        ["assessment purpose", "ILO-1", "ILO-2"],
        ["formative", "0", "0"],
        ["summative", "0", "0"],
        ["unspecified", "3", "1"],
    ]


def test_demo_ilo_coverage_csv(demo_client):
    r = demo_client.get(f"/dumps/{FIXTURE_DUMP_ID}/ilo-coverage.csv")
    assert r.status_code == 200
    assert r.headers["content-type"] == "text/csv; charset=utf-8"
    assert r.headers["content-disposition"] == (
        f'attachment; filename="ilo-coverage-{FIXTURE_DUMP_ID}.csv"')
    rows = _csv_rows(r.text)
    assert rows == [
        ["code", "name", "ILO-1", "ILO-2"],
        ["DEMO-01", "Foundations of Demo Studies", "TRUE", "FALSE"],
        ["DEMO-02", "Demo Research Methods", "FALSE", "TRUE"],
        ["DEMO-03", "Demo Capstone Project", "TRUE", "FALSE"],
    ]


def test_demo_ilo_csv_unknown_dump_is_404(demo_client):
    assert demo_client.get("/dumps/nope/assessments-per-ilo.csv").status_code == 404
    assert demo_client.get("/dumps/nope/ilo-coverage.csv").status_code == 404


def test_demo_fixture_long_text_body_is_a_rich_text_document(demo_data):
    from app.validation.cells import as_text

    for dump_dir in (FIXTURE_DUMP_DIR, FIXTURE_DUMP_DIR_Y2):
        from app.store.archive import Dump
        from app.validation.context import ModelContext
        ctx = ModelContext(Dump(dump_dir).model())
        bodies = [
            cell["value"]
            for record in ctx.records()
            for cell in record["fields"].values()
            if cell.get("type") == "long-text" and ctx.text_fetched(cell)
        ]
        assert bodies, f"no fetched document body in {dump_dir.name}"
        for body in bodies:
            assert isinstance(body, dict) and body.get("type") == "doc"
            assert body["content"][0]["type"] == "paragraph"
            assert as_text(body).strip(), "ProseMirror body did not parse to text"
