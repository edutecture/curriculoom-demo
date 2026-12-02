from __future__ import annotations

import pytest

from app import diff
from builders import ModelBuilder, curricula_of
from conftest import write_dump


def _model(**curriculum) -> dict:
    b = ModelBuilder()
    b.course("201", "Course Alpha", course_code="DEMO-99")
    m = b.build()
    curricula_of(m)["90412"] = curriculum
    return m


@pytest.mark.parametrize("label", ["2025-2026", "25-26", "25/26", "DS26",
                                   "Demo Studies 2024-2025"])
def test_has_year_accepts_labels_that_name_a_year(label):
    assert diff._has_year(label)


@pytest.mark.parametrize("label", ["Master in Demo Studies", "Test", "  "])
def test_has_year_rejects_a_bare_programme_name(label):
    assert not diff._has_year(label)


def test_snapshot_year_never_returns_a_label_that_names_no_year():
    assert diff.snapshot_year(_model(description="Master in Demo Studies")) == ""
    assert diff.snapshot_year(
        _model(description="Demo Studies 2024-2025")) == "Demo Studies 2024-2025"
    assert diff.snapshot_year(
        _model(abbreviation="DS26", description="Master in Demo Studies")) == "DS26"


def _manifest(dump_id: str, record: str, ay: str | None) -> dict:
    m = {
        "schema_version": 1, "dump_id": dump_id, "programme_id": record, "label": "s",
        "started_at": "2026-09-14T00:00:00+00:00",
        "finished_at": "2026-09-14T00:00:30+00:00", "status": "complete",
        "source_user": {"name": "T", "email": "t@example.org"},
        "programme": {"id": record, "name": "Test Programme"},
        "curricula": [{"curriculum_ref": "90412"}],
        "counts": {}, "requests": [], "errors": [],
    }
    if ay is not None:
        m["academic_year"] = ay
    return m


def test_a_snapshot_without_a_manifest_year_borrows_its_siblings(tmp_data):
    old = write_dump("20260101T000000Z__programme-100__old",
                     model=_model(abbreviation="DS26"),
                     manifest=_manifest("20260101T000000Z__programme-100__old", "100", None))
    write_dump("20260601T000000Z__programme-100__new", model=_model(abbreviation="DS26"),
               manifest=_manifest("20260601T000000Z__programme-100__new", "100",
                                  "2025-2026"))
    other = write_dump("20260301T000000Z__programme-200__x",
                       model=_model(abbreviation="DS27"),
                       manifest=_manifest("20260301T000000Z__programme-200__x", "200", None))
    assert diff.dump_academic_year(old, old.model()) == "2025-2026"
    assert diff.dump_academic_year(other, other.model()) == "DS27"


def test_no_year_anywhere_stays_unknown(tmp_data):
    d = write_dump("20260101T000000Z__programme-300__y",
                   model=_model(description="Master in Demo Studies"),
                   manifest=_manifest("20260101T000000Z__programme-300__y", "300", None))
    assert diff.dump_academic_year(d, d.model()) == ""


def test_a_year_is_not_borrowed_when_the_siblings_disagree(tmp_data):
    write_dump("20260101T000000Z__programme-100__y1", model=_model(abbreviation="DS26"),
               manifest=_manifest("20260101T000000Z__programme-100__y1", "100", "2025-2026"))
    write_dump("20260201T000000Z__programme-100__y2", model=_model(abbreviation="DS27"),
               manifest=_manifest("20260201T000000Z__programme-100__y2", "100", "2026-2027"))
    undated = write_dump("20260301T000000Z__programme-100__undated",
                         model=_model(abbreviation="DS24"),
                         manifest=_manifest("20260301T000000Z__programme-100__undated",
                                            "100", None))
    assert diff.dump_academic_year(undated, undated.model()) == "DS24"

