from __future__ import annotations

from pathlib import Path

import pytest

from app.reports import build, build_common
from app.reports.spec import ReportSpec
from app.store import overrides

FIXTURE_DATA_DIR = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
DEMO_Y1 = "20260101T000000Z__programme-1000__demo"


@pytest.fixture
def demo_data(tmp_path, monkeypatch):
    from app import config
    if not (FIXTURE_DATA_DIR / "dumps" / DEMO_Y1).is_dir():
        pytest.skip("demo dumps not available")
    monkeypatch.setattr(config, "DATA_DIR", FIXTURE_DATA_DIR)
    monkeypatch.setattr(config, "DUMPS_DIR", FIXTURE_DATA_DIR / "dumps")
    monkeypatch.setattr(config, "OVERRIDES_DB", tmp_path / "overrides.sqlite")
    monkeypatch.setattr(config, "INDEX_DB", tmp_path / "index.sqlite")
    monkeypatch.setattr(config, "AUDIT_LOG", tmp_path / "audit.jsonl")
    return FIXTURE_DATA_DIR


def _spec(**kw) -> ReportSpec:
    return ReportSpec(kind="checks", snapshot_a=DEMO_Y1, **kw)


def _first_finding(doc):
    for s in doc.sections:
        for r in s.rows:
            return s.key, r.cells[0], r.ref
    raise AssertionError("the demo snapshot has no finding to acknowledge")


def _ay():
    from app.store import archive
    dump = archive.get_dump(DEMO_Y1)
    return build_common._academic_year(dump, dump.model())


def test_an_acknowledged_finding_is_marked_in_the_report(demo_data):
    code, rid, key = _first_finding(build.build(_spec()))
    overrides.set_override(_ay(), code, rid, key, active=True)
    doc = build.build(_spec())
    section = next(s for s in doc.sections if s.key == code)
    row = next(r for r in section.rows if r.cells[0] == rid and r.ref == key)
    assert row.acknowledged is True


def test_a_cleared_acknowledgement_is_not_applied(demo_data):
    code, rid, key = _first_finding(build.build(_spec()))
    overrides.set_override(_ay(), code, rid, key, active=True)
    overrides.set_override(_ay(), code, rid, key, active=False)
    doc = build.build(_spec())
    section = next(s for s in doc.sections if s.key == code)
    assert not any(r.acknowledged for r in section.rows)


def test_hide_acknowledged_removes_the_row_and_says_how_many(demo_data):
    code, rid, key = _first_finding(build.build(_spec()))
    overrides.set_override(_ay(), code, rid, key, active=True)
    full = next(s for s in build.build(_spec()).sections if s.key == code)
    doc = build.build(_spec(hide_acknowledged=True))
    section = next(s for s in doc.sections if s.key == code)
    assert len(section.rows) == len(full.rows) - 1
    assert not any(r.cells[0] == rid and r.ref == key for r in section.rows)
    assert "1 acknowledged finding hidden" in section.subtitle
    assert dict(doc.meta)["Acknowledged findings hidden"] == "1"


def test_nothing_hidden_means_no_hidden_note(demo_data):
    doc = build.build(_spec(hide_acknowledged=True))
    assert "Acknowledged findings hidden" not in dict(doc.meta)
    assert not any(s.subtitle for s in doc.sections)
