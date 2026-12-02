from __future__ import annotations

from app import diff
from builders import ModelBuilder, curricula_of
from conftest import write_dump

SNAP_A = "20260101T000000Z__programme-100__a"
SNAP_B = "20270101T000000Z__programme-100__b"


def _model(*, weight: str, abbreviation: str) -> dict:
    b = ModelBuilder()
    b.course("201", "Course Alpha", course_code="DEMO-99", block=weight)
    b.assessment("301", "Exam", "201", weight=weight,
                 implementation="Individual", mandatory="Yes")
    m = b.build()
    curricula_of(m)["90412"]["abbreviation"] = abbreviation
    return m


def _manifest(ay: str, dump_id: str, started: str) -> dict:
    return {
        "schema_version": 1, "dump_id": dump_id, "programme_id": "100", "label": "s",
        "started_at": started, "finished_at": started, "status": "complete",
        "source_user": {"name": "T", "email": "t@example.org"}, "academic_year": ay,
        "programme": {"id": "100", "name": "Test Programme"},
        "curricula": [{"curriculum_ref": "90412"}],
        "counts": {}, "requests": [], "errors": [],
    }


def test_side_labels_name_both_academic_years():
    old, new = diff._side_labels(
        {"snapshot_id": "a", "when": "2026-01-01T00:00:00+00:00", "year": "2024-2025"},
        {"snapshot_id": "b", "when": "2027-01-01T00:00:00+00:00", "year": "2025-2026"})
    assert old == "OLD :: 2024-2025"
    assert new == "NEW :: 2025-2026"


def test_side_labels_say_unknown_rather_than_going_blank():
    old, new = diff._side_labels(
        {"snapshot_id": "a", "when": "2026-01-01T00:00:00+00:00", "year": ""},
        {"snapshot_id": "b", "when": "2027-01-01T00:00:00+00:00", "year": "2025-2026"})
    assert old == "OLD :: unknown year"
    assert new == "NEW :: 2025-2026"


def test_side_labels_disambiguate_two_snapshots_of_one_year_by_capture_time():
    old, new = diff._side_labels(
        {"snapshot_id": "a", "when": "2026-01-01T00:00:00+00:00", "year": "2025-2026"},
        {"snapshot_id": "b", "when": "2026-06-01T00:00:00+00:00", "year": "2025-2026"})
    assert old == "OLD :: 2025-2026 · earlier snapshot"
    assert new == "NEW :: 2025-2026 · later snapshot"
    old2, new2 = diff._side_labels(
        {"snapshot_id": "b", "when": "2026-06-01T00:00:00+00:00", "year": "2025-2026"},
        {"snapshot_id": "a", "when": "2026-01-01T00:00:00+00:00", "year": "2025-2026"})
    assert old2 == "OLD :: 2025-2026 · later snapshot"
    assert new2 == "NEW :: 2025-2026 · earlier snapshot"


def test_side_labels_call_a_self_diff_a_self_diff():
    old, new = diff._side_labels(
        {"snapshot_id": "a", "when": "2026-01-01T00:00:00+00:00", "year": "2025-2026"},
        {"snapshot_id": "a", "when": "2026-01-01T00:00:00+00:00", "year": "2025-2026"})
    assert old == "OLD :: 2025-2026 · same snapshot"
    assert new == "NEW :: 2025-2026 · same snapshot"


def test_course_diff_carries_the_labels(tmp_data):
    write_dump(SNAP_A, model=_model(weight="40", abbreviation="DS26"),
               manifest=_manifest("2024-2025", SNAP_A, "2026-01-01T00:00:00+00:00"))
    write_dump(SNAP_B, model=_model(weight="70", abbreviation="DS27"),
               manifest=_manifest("2025-2026", SNAP_B, "2027-01-01T00:00:00+00:00"))
    d = diff.course_diff("DEMO-99", SNAP_A, SNAP_B)
    assert d["a"]["label"] == "OLD :: 2024-2025"
    assert d["b"]["label"] == "NEW :: 2025-2026"


def test_snapshot_pair_diff_carries_the_labels(tmp_data):
    write_dump(SNAP_A, model=_model(weight="40", abbreviation="DS26"),
               manifest=_manifest("2024-2025", SNAP_A, "2026-01-01T00:00:00+00:00"))
    write_dump(SNAP_B, model=_model(weight="70", abbreviation="DS27"),
               manifest=_manifest("2025-2026", SNAP_B, "2027-01-01T00:00:00+00:00"))
    pair = diff.snapshot_pair_diff(SNAP_A, SNAP_B)
    assert pair["a"]["label"] == "OLD :: 2024-2025"
    assert pair["b"]["label"] == "NEW :: 2025-2026"


def test_markdown_headings_use_the_labels(tmp_data):
    write_dump(SNAP_A, model=_model(weight="40", abbreviation="DS26"),
               manifest=_manifest("2024-2025", SNAP_A, "2026-01-01T00:00:00+00:00"))
    write_dump(SNAP_B, model=_model(weight="70", abbreviation="DS27"),
               manifest=_manifest("2025-2026", SNAP_B, "2027-01-01T00:00:00+00:00"))
    md = diff.to_markdown(diff.course_diff("DEMO-99", SNAP_A, SNAP_B))
    assert "**OLD :: 2024-2025:**" in md
    assert "**NEW :: 2025-2026:**" in md
    assert "| Field | OLD :: 2024-2025 | NEW :: 2025-2026 |" in md
    assert "| Property | OLD :: 2024-2025 | NEW :: 2025-2026 |" in md
    assert "Year / curriculum" in md


import pytest                                   # noqa: E402
from fastapi.testclient import TestClient       # noqa: E402


@pytest.fixture
def client(tmp_data):
    from app.main import app
    return TestClient(app)


def _seed_pair():
    write_dump(SNAP_A, model=_model(weight="40", abbreviation="DS26"),
               manifest=_manifest("2024-2025", SNAP_A, "2026-01-01T00:00:00+00:00"))
    write_dump(SNAP_B, model=_model(weight="70", abbreviation="DS27"),
               manifest=_manifest("2025-2026", SNAP_B, "2027-01-01T00:00:00+00:00"))


def test_course_diff_page_headers_name_the_years(client, tmp_data):
    _seed_pair()
    r = client.get(f"/courses/DEMO-99/diff?a={SNAP_A}&b={SNAP_B}")
    assert r.status_code == 200
    assert "OLD :: 2024-2025" in r.text
    assert "NEW :: 2025-2026" in r.text
    assert "A (old)" not in r.text and "B (new)" not in r.text


def test_compare_page_headers_name_the_years(client, tmp_data):
    _seed_pair()
    r = client.get(f"/compare?a={SNAP_A}&b={SNAP_B}")
    assert r.status_code == 200
    assert "OLD :: 2024-2025" in r.text
    assert "NEW :: 2025-2026" in r.text
    assert "A (old)" not in r.text and "B (new)" not in r.text


def test_course_diff_markdown_download_names_the_years(client, tmp_data):
    _seed_pair()
    r = client.get(f"/courses/DEMO-99/diff.md?a={SNAP_A}&b={SNAP_B}")
    assert r.status_code == 200
    assert "OLD :: 2024-2025" in r.text and "NEW :: 2025-2026" in r.text
