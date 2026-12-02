from __future__ import annotations

import io
import json
import shutil
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config
from app.reports import build, render_md
from app.reports.spec import ReportSpec
from app.store import archive, export

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "dumps"
DEMO = "20260101T000000Z__programme-1000__demo"
OTHER = "20270101T000000Z__programme-1000__demo"
NOTICE = "Fictional demo data"


@pytest.fixture
def archive_dir(tmp_path, monkeypatch):
    dumps = tmp_path / "dumps"
    shutil.copytree(FIXTURES, dumps)
    man_path = dumps / DEMO / "manifest.json"
    man = json.loads(man_path.read_text(encoding="utf-8"))
    man["source"] = {"kind": "demo"}
    man_path.write_text(json.dumps(man, indent=2), encoding="utf-8")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DUMPS_DIR", dumps)
    monkeypatch.setattr(config, "INDEX_DB", tmp_path / "index.sqlite")
    monkeypatch.setattr(config, "AUDIT_LOG", tmp_path / "audit.jsonl")
    monkeypatch.setattr(config, "OVERRIDES_DB", tmp_path / "overrides.sqlite")
    monkeypatch.setattr(config, "SOURCE_MODE", "api")
    return dumps


@pytest.fixture
def client(archive_dir):
    from app.main import app
    return TestClient(app)


def test_helper_reads_the_stored_manifest_only(archive_dir):
    assert archive.get_dump(DEMO).is_demo() is True
    assert archive.get_dump(OTHER).is_demo() is False
    assert archive.is_demo_manifest({"source": {"kind": "demo"}})
    for m in ({}, None, {"source": None}, {"source": "demo"},
              {"source": {"kind": "api"}}, {"source": {"kind": "unknown"}}):
        assert not archive.is_demo_manifest(m)


def test_runtime_banner_is_not_what_marks_a_snapshot(client):
    r = client.get("/dumps")
    assert "Demo mode" not in r.text
    assert NOTICE in r.text


def test_demo_mode_banner_claims_nothing_about_the_archive(client, monkeypatch):
    monkeypatch.setattr(config, "SOURCE_MODE", "demo")
    html = client.get("/dumps").text
    assert "Demo mode - new snapshots come from the built-in fictional programmes" in html
    assert "all data is fictional" not in html
    assert html.count(NOTICE) == 1


def test_dump_list_marks_only_the_demo_row(client):
    html = client.get("/dumps").text
    assert html.count(NOTICE) == 1


def test_dump_detail_page(client):
    assert NOTICE in client.get(f"/dumps/{DEMO}").text
    assert NOTICE not in client.get(f"/dumps/{OTHER}").text


def test_course_page_marks_the_snapshot_it_shows(client):
    from app import diff
    dump = archive.get_dump(DEMO)
    year = diff.dump_academic_year(dump, dump.model())
    assert NOTICE in client.get("/courses/DEMO-01", params={"ay": year}).text
    other = archive.get_dump(OTHER)
    other_year = diff.dump_academic_year(other, other.model())
    assert other_year != year
    assert NOTICE not in client.get("/courses/DEMO-01",
                                    params={"ay": other_year}).text


def test_compare_page_marks_the_stamped_side(client):
    html = client.get("/compare", params={"a": DEMO, "b": OTHER}).text
    assert html.count(NOTICE) == 1
    swapped = client.get("/compare", params={"a": OTHER, "b": DEMO}).text
    assert swapped.count(NOTICE) == 1


def test_course_diff_page_marks_the_stamped_side(client):
    html = client.get("/courses/DEMO-01/diff", params={"a": DEMO, "b": OTHER}).text
    assert html.count('demo-badge"') == 1
    assert f"**Data:** {NOTICE} (snapshot A only)" in html


def test_course_diff_markdown_names_the_data(client):
    r = client.get("/courses/DEMO-01/diff.md", params={"a": DEMO, "b": OTHER})
    assert f"**Data:** {NOTICE} (snapshot A only)" in r.text


def test_checks_report_title_block(archive_dir):
    doc = build.build(ReportSpec(kind="checks", snapshot_a=DEMO))
    assert dict(doc.meta)["Data"] == NOTICE
    assert doc.meta[0][0] == "Data"
    assert NOTICE in render_md.render(doc)
    plain = build.build(ReportSpec(kind="checks", snapshot_a=OTHER))
    assert "Data" not in dict(plain.meta)
    assert NOTICE not in render_md.render(plain)


def test_diff_report_title_block(archive_dir):
    doc = build.build(ReportSpec(kind="diff", snapshot_a=DEMO, snapshot_b=OTHER))
    assert dict(doc.meta)["Data"] == f"{NOTICE} (snapshot A only)"
    assert NOTICE in render_md.render(doc)
    both = Path(archive_dir / OTHER / "manifest.json")
    man = json.loads(both.read_text(encoding="utf-8"))
    man["source"] = {"kind": "demo"}
    both.write_text(json.dumps(man), encoding="utf-8")
    doc = build.build(ReportSpec(kind="diff", snapshot_a=DEMO, snapshot_b=OTHER))
    assert dict(doc.meta)["Data"] == NOTICE


def test_export_zip_manifest_carries_the_notice(archive_dir):
    def manifest_in_zip(dump_id):
        data = export.dump_zip_bytes(archive.get_dump(dump_id))
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            return json.loads(zf.read(f"{dump_id}/manifest.json"))
    assert manifest_in_zip(DEMO)["data_notice"] == NOTICE
    assert manifest_in_zip(DEMO)["source"] == {"kind": "demo"}
    assert "data_notice" not in manifest_in_zip(OTHER)
    on_disk = json.loads((archive_dir / DEMO / "manifest.json").read_text())
    assert "data_notice" not in on_disk


def test_actions_markdown_names_the_data(client):
    r = client.get(f"/dumps/{DEMO}/actions.md")
    assert r.status_code == 200
    assert NOTICE in r.text
