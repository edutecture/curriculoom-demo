from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import diff
from builders import ModelBuilder
from conftest import write_dump

OLD_AY = "20260101T000000Z__programme-100__old"
NEW_AY = "20270101T000000Z__programme-200__new"
OLD_AY_LATE = "20270301T000000Z__programme-100__old"
NEW_AY_EARLY = "20270101T000000Z__programme-200__new"


def _snap(sid: str, year: str, when: str) -> dict:
    return {"snapshot_id": sid, "year": year, "when": when}


def test_default_pair_puts_the_earlier_academic_year_on_a():
    snaps = [
        _snap("s-2024", "2024-2025", "2027-03-01T00:00:00+00:00"),
        _snap("s-2025", "2025-2026", "2027-01-01T00:00:00+00:00"),
    ]
    assert diff.default_diff_pair(snaps) == ("s-2024", "s-2025")


def test_default_pair_takes_the_two_newest_years_older_first():
    snaps = [
        _snap("s-2023", "2023-2024", "2027-05-01T00:00:00+00:00"),
        _snap("s-2025", "2025-2026", "2027-02-01T00:00:00+00:00"),
        _snap("s-2024", "2024-2025", "2027-01-01T00:00:00+00:00"),
    ]
    assert diff.default_diff_pair(snaps) == ("s-2024", "s-2025")


def test_default_pair_orders_one_academic_year_by_capture_time():
    snaps = [
        _snap("late", "2025-2026", "2026-06-01T00:00:00+00:00"),
        _snap("early", "2025-2026", "2026-01-01T00:00:00+00:00"),
    ]
    assert diff.default_diff_pair(snaps) == ("early", "late")
    assert diff.default_diff_pair(list(reversed(snaps))) == ("early", "late")


def test_default_pair_within_the_newest_year_ignores_older_years():
    snaps = [
        _snap("y24", "2024-2025", "2026-09-01T00:00:00+00:00"),
        _snap("y25-late", "2025-2026", "2026-06-01T00:00:00+00:00"),
        _snap("y25-early", "2025-2026", "2026-01-01T00:00:00+00:00"),
    ]
    assert diff.default_diff_pair(snaps) == ("y25-early", "y25-late")


def test_default_pair_with_curriculum_fallback_labels_follows_the_cohort():
    snaps = [
        _snap("m26", "DS26", "2027-06-01T00:00:00+00:00"),
        _snap("m27", "DS27", "2027-01-01T00:00:00+00:00"),
    ]
    assert diff.default_diff_pair(snaps) == ("m26", "m27")


def test_default_pair_degrades_for_one_or_no_snapshot():
    assert diff.default_diff_pair([_snap("only", "2025-2026", "x")]) == ("only", "only")
    assert diff.default_diff_pair([]) == ("", "")


def test_sides_reversed_when_a_is_the_later_academic_year():
    older = _snap("a", "2024-2025", "2027-03-01T00:00:00+00:00")
    newer = _snap("b", "2025-2026", "2027-01-01T00:00:00+00:00")
    assert diff.sides_reversed(newer, older) is True
    assert diff.sides_reversed(older, newer) is False


def test_sides_reversed_falls_back_to_capture_time_within_one_year():
    early = _snap("a", "2025-2026", "2026-01-01T00:00:00+00:00")
    late = _snap("b", "2025-2026", "2026-06-01T00:00:00+00:00")
    assert diff.sides_reversed(late, early) is True
    assert diff.sides_reversed(early, late) is False


def test_sides_reversed_is_never_true_without_proof():
    s = _snap("a", "2025-2026", "2026-01-01T00:00:00+00:00")
    assert diff.sides_reversed(s, dict(s)) is False
    assert diff.sides_reversed(_snap("a", "DS27", "2027"),
                               _snap("b", "DS26", "2026")) is False
    assert diff.sides_reversed(_snap("a", "", "2027"),
                               _snap("b", "2024-2025", "2026")) is False


def _model(weight: str) -> dict:
    b = ModelBuilder()
    b.course("201", "Course Alpha", course_code="DEMO-99", block=weight)
    b.assessment("301", "Exam", "201", weight=weight,
                 implementation="Individual", mandatory="Yes")
    return b.build()


def _manifest(dump_id: str, record: str, ay: str, started: str) -> dict:
    return {
        "schema_version": 1, "dump_id": dump_id, "programme_id": record, "label": "s",
        "started_at": started, "finished_at": started, "status": "complete",
        "source_user": {"name": "T", "email": "t@example.org"}, "academic_year": ay,
        "programme": {"id": record, "name": "Test Programme"},
        "curricula": [{"curriculum_ref": "90412"}],
        "counts": {}, "requests": [], "errors": [],
    }


def _seed(old_id: str, old_when: str, new_id: str, new_when: str) -> None:
    write_dump(old_id, model=_model("40"),
               manifest=_manifest(old_id, "100", "2024-2025", old_when))
    write_dump(new_id, model=_model("70"),
               manifest=_manifest(new_id, "200", "2025-2026", new_when))


@pytest.fixture
def seeded(tmp_data):
    _seed(OLD_AY, "2026-01-01T00:00:00+00:00", NEW_AY, "2027-01-01T00:00:00+00:00")
    return tmp_data


@pytest.fixture
def seeded_out_of_order(tmp_data):
    _seed(OLD_AY_LATE, "2027-03-01T00:00:00+00:00",
          NEW_AY_EARLY, "2027-01-01T00:00:00+00:00")
    return tmp_data


@pytest.fixture
def client(seeded):
    from app.main import app
    return TestClient(app)


@pytest.fixture
def client_out_of_order(seeded_out_of_order):
    from app.main import app
    return TestClient(app)


def test_both_diff_shapes_carry_sides_reversed(seeded_out_of_order):
    assert diff.course_diff("DEMO-99", NEW_AY_EARLY, OLD_AY_LATE)["sides_reversed"] is True
    assert diff.course_diff("DEMO-99", OLD_AY_LATE, NEW_AY_EARLY)["sides_reversed"] is False
    assert diff.snapshot_pair_diff(NEW_AY_EARLY, OLD_AY_LATE)["sides_reversed"] is True
    assert diff.snapshot_pair_diff(OLD_AY_LATE, NEW_AY_EARLY)["sides_reversed"] is False


def _selected(html: str, select_id: str) -> str:
    block = html.split(f'<select id="{select_id}"', 1)[1].split("</select>", 1)[0]
    chosen = block.split("selected", 1)[0].rsplit('value="', 1)[1]
    return chosen.split('"', 1)[0]


_HEAD = "<th>OLD :: 2024-2025</th><th>NEW :: 2025-2026</th>"


def test_diff_page_defaults_to_old_equals_the_earlier_year(client):
    r = client.get("/courses/DEMO-99/diff")
    assert r.status_code == 200
    assert _selected(r.text, "a") == OLD_AY
    assert _selected(r.text, "b") == NEW_AY
    assert _HEAD in r.text
    assert "wrong way round" not in r.text


def test_diff_page_default_goes_by_year_not_capture_order(client_out_of_order):
    r = client_out_of_order.get("/courses/DEMO-99/diff")
    assert r.status_code == 200
    assert _selected(r.text, "a") == OLD_AY_LATE
    assert _selected(r.text, "b") == NEW_AY_EARLY
    assert _HEAD in r.text
    assert "wrong way round" not in r.text


def test_diff_page_warns_with_a_swap_link_when_a_is_later(client):
    r = client.get(f"/courses/DEMO-99/diff?a={NEW_AY}&b={OLD_AY}")
    assert r.status_code == 200
    assert "wrong way round" in r.text
    assert f"/courses/DEMO-99/diff?a={OLD_AY}&amp;b={NEW_AY}" in r.text \
        or f"/courses/DEMO-99/diff?a={OLD_AY}&b={NEW_AY}" in r.text


def test_diff_page_does_not_warn_on_a_chronological_pair_captured_out_of_order(
        client_out_of_order):
    r = client_out_of_order.get(f"/courses/DEMO-99/diff?a={OLD_AY_LATE}&b={NEW_AY_EARLY}")
    assert r.status_code == 200
    assert "wrong way round" not in r.text


def test_api_diff_defaults_to_the_older_side_on_a(client, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "API_TOKEN", "sides-test-token")
    r = client.get("/api/v1/courses/DEMO-99/diff",
                   headers={"Authorization": "Bearer sides-test-token"})
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["a"]["snapshot_id"] == OLD_AY
    assert data["b"]["snapshot_id"] == NEW_AY


def test_compare_page_warns_with_a_swap_link_when_a_is_later(client):
    r = client.get(f"/compare?a={NEW_AY}&b={OLD_AY}")
    assert r.status_code == 200
    assert "wrong way round" in r.text
    assert (f"/compare?a={OLD_AY}&amp;b={NEW_AY}" in r.text
            or f"/compare?a={OLD_AY}&b={NEW_AY}" in r.text)
    assert "wrong way round" not in client.get(
        f"/compare?a={OLD_AY}&b={NEW_AY}").text


@pytest.mark.parametrize("ay", ["", "2024-2025"])
def test_course_page_compare_links_put_the_older_side_on_a(client, ay):
    r = client.get("/courses/DEMO-99" + (f"?ay={ay}" if ay else ""))
    assert r.status_code == 200
    assert (f"/courses/DEMO-99/diff?a={OLD_AY}&amp;b={NEW_AY}" in r.text
            or f"/courses/DEMO-99/diff?a={OLD_AY}&b={NEW_AY}" in r.text)
    assert f"diff?a={NEW_AY}" not in r.text


FIXTURE_DUMPS = Path(__file__).resolve().parent / "fixtures" / "dumps"
DEMO_Y1 = "20260101T000000Z__programme-1000__demo"
DEMO_Y2 = "20270101T000000Z__programme-1000__demo"


@pytest.fixture
def demo_ay(tmp_path, monkeypatch):
    from app import config
    if not (FIXTURE_DUMPS / DEMO_Y1).is_dir():
        pytest.skip("demo dumps not available")
    dumps = tmp_path / "data" / "dumps"
    for sid, ay in ((DEMO_Y1, "2025-2026"), (DEMO_Y2, "2026-2027")):
        shutil.copytree(FIXTURE_DUMPS / sid, dumps / sid)
        man_path = dumps / sid / "manifest.json"
        man = json.loads(man_path.read_text(encoding="utf-8"))
        man["academic_year"] = ay
        man_path.write_text(json.dumps(man), encoding="utf-8")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "DUMPS_DIR", dumps)
    monkeypatch.setattr(config, "OVERRIDES_DB", tmp_path / "overrides.sqlite")
    monkeypatch.setattr(config, "INDEX_DB", tmp_path / "index.sqlite")
    monkeypatch.setattr(config, "AUDIT_LOG", tmp_path / "audit.jsonl")
    return dumps


def test_report_builder_reorients_a_reversed_selection(demo_ay):
    from app.reports import build
    from app.reports.spec import ReportSpec

    assert diff.snapshot_pair_diff(DEMO_Y2, DEMO_Y1)["sides_reversed"] is True
    normal = build.build(ReportSpec(kind="diff", snapshot_a=DEMO_Y1,
                                    snapshot_b=DEMO_Y2))
    doc = build.build(ReportSpec(kind="diff", snapshot_a=DEMO_Y2,
                                 snapshot_b=DEMO_Y1))
    meta = dict(doc.meta)
    assert doc.meta[0][0] == "Side order"
    assert "swapped" in meta["Side order"].lower()
    assert meta["Snapshot A"] == DEMO_Y1
    assert meta["Snapshot B"] == DEMO_Y2
    section = next(s for s in doc.sections[1:] if s.rows)
    assert section.columns[1] == "OLD :: 2025-2026"
    assert section.columns[2] == "NEW :: 2026-2027"
    assert [s.rows for s in doc.sections] == [s.rows for s in normal.sections]
    assert "Side order" not in dict(normal.meta)
