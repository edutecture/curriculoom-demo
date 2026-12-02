from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from builders import ModelBuilder, record_of
from conftest import small_model_dict, write_dump
from app.validation.engine import run_validation


@pytest.fixture
def client(tmp_data):
    from app.main import app
    return TestClient(app)


def _manifest(ay: str) -> dict:
    return {
        "schema_version": 1, "dump_id": "x", "programme_id": "100", "label": "s",
        "started_at": "2026-09-14T00:00:00+00:00",
        "finished_at": "2026-09-14T00:00:30+00:00", "status": "complete",
        "source_user": {"name": "T", "email": "t@example.org"}, "academic_year": ay,
        "programme": {"id": "100", "name": "Test Programme"},
        "curricula": [{"curriculum_ref": "90412"}],
        "counts": {}, "requests": [], "errors": [],
    }


def _one_course_model(code: str) -> dict:
    b = ModelBuilder()
    b.ilo("771", "ILO-1", "d", goal_ids=["99001"])
    b.goal("99001", "A-1", "d", ilos=["771"])
    b.course("201", "Only Course", goals=["99001"], course_code=code)
    b.assessment("301", "Exam", "201", weight="100", implementation="Individual",
                 mandatory="Yes", resit="Yes", a_type="Sit-down exam",
                 goals=["99001"])
    return b.build()


def _seed():
    d1 = write_dump("20241001T000000Z__programme-100__a", model=small_model_dict(),
                    manifest=_manifest("2024-2025"))
    d1.write_validation(run_validation(d1))
    d2 = write_dump("20251001T000000Z__programme-100__b", model=_one_course_model("DEMO-01"),
                    manifest=_manifest("2025-2026"))
    d2.write_validation(run_validation(d2))
    d3 = write_dump("20261001T000000Z__programme-100__c", model=small_model_dict(),
                    manifest=_manifest("2026-2027"))
    d3.write_validation(run_validation(d3))


def test_index_default_is_newest_per_course(tmp_data):
    _seed()
    from app.web.views.courses import _courses_index
    rows, years = _courses_index()
    assert years == ["2026-2027", "2025-2026", "2024-2025"]
    by = {r["code"]: r for r in rows}
    assert by["DEMO-01"]["year"] == "2026-2027" and by["DEMO-01"]["snapshot_count"] == 3
    assert by["DEMO-02"]["year"] == "2026-2027" and by["DEMO-02"]["snapshot_count"] == 2
    assert all(r["has_snapshot"] for r in rows)


def test_index_for_a_year_marks_missing_courses(tmp_data):
    _seed()
    from app.web.views.courses import _courses_index
    rows, _ = _courses_index("2025-2026")
    by = {r["code"]: r for r in rows}
    assert by["DEMO-01"]["has_snapshot"] is True
    assert by["DEMO-01"]["snapshot_id"] == "20251001T000000Z__programme-100__b"
    assert by["DEMO-02"]["has_snapshot"] is False
    assert by["DEMO-02"]["snapshot_id"] is None
    assert by["DEMO-02"]["year"] == "2025-2026"


def test_courses_page_year_dropdown_and_missing_marker(client, tmp_data):
    _seed()
    r = client.get("/courses?ay=2025-2026")
    assert r.status_code == 200
    assert "no snapshot this year" in r.text
    assert 'href="/courses/DEMO-01?ay=2025-2026"' in r.text
    assert '<option value="2025-2026" selected>' in r.text


def test_course_page_renders_chosen_year(client, tmp_data):
    _seed()
    r = client.get("/courses/DEMO-01?ay=2024-2025")
    assert r.status_code == 200
    assert "20241001T000000Z__programme-100__a" in r.text
    assert '<option value="2024-2025" selected>' in r.text


def test_course_page_defaults_to_newest(client, tmp_data):
    _seed()
    r = client.get("/courses/DEMO-01")
    assert r.status_code == 200
    assert "20261001T000000Z__programme-100__c" in r.text


def test_index_default_follows_the_academic_year_not_the_capture_order(tmp_data):
    newer = write_dump("20260101T000000Z__programme-100__this-year",
                       model=_one_course_model("DEMO-01"),
                       manifest=_manifest("2026-2027"))
    newer.write_validation(run_validation(newer))
    older = write_dump("20260601T000000Z__programme-100__last-year-again",
                       model=_one_course_model("DEMO-01"),
                       manifest=_manifest("2025-2026"))
    older.write_validation(run_validation(older))
    from app.web.views.courses import _courses_index
    (row,), _years = _courses_index()
    assert (row["year"], row["snapshot_id"]) == ("2026-2027", newer.dump_id)
    assert row["snapshot_count"] == 2


def test_index_lists_a_course_once_when_its_code_changes_case(tmp_data):
    for stamp, code, ay in (("20250101", "DEMO-01", "2025-2026"),
                            ("20260101", "demo-01", "2026-2027")):
        d = write_dump(f"{stamp}T000000Z__programme-100__s",
                       model=_one_course_model(code), manifest=_manifest(ay))
        d.write_validation(run_validation(d))
    from app.web.views.courses import _courses_index
    (row,), _years = _courses_index()
    assert (row["code"], row["year"], row["snapshot_count"]) == ("demo-01", "2026-2027", 2)


def test_course_page_acknowledges_under_the_code_as_the_snapshot_writes_it(client, tmp_data):
    model = _one_course_model("DEMO-01")
    record_of(model, "301")["fields"]["assessment_weight_percent"]["value"] = "90"
    d = write_dump("20260101T000000Z__programme-100__s", model=model,
                   manifest=_manifest("2026-2027"))
    d.write_validation(run_validation(d))
    for url in ("/courses/DEMO-01", "/courses/demo-01"):
        html = client.get(url).text
        assert 'name="course_code" value="DEMO-01"' in html, url
        assert 'name="course_code" value="demo-01"' not in html, url

