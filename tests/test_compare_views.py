from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import config, diff
from app.validation.engine import run_validation
from builders import ModelBuilder, record_of
from conftest import write_dump

TOKEN = "t0ken-for-tests"


@pytest.fixture
def client(tmp_data, monkeypatch):
    from app.main import app
    monkeypatch.setattr(config, "API_TOKEN", TOKEN)
    return TestClient(app, follow_redirects=False)


def _api(client, path: str):
    return client.get(path, headers={"Authorization": f"Bearer {TOKEN}"})


def _store(sid: str, year: str, courses: dict, *, programme: str = "Programme P",
           record: str = "100", weights: dict | None = None, validate: bool = False):
    b = ModelBuilder(programme_id=record, name=programme)
    for n, (code, name) in enumerate(courses.items()):
        cid, aid = str(201 + n), str(301 + n)
        b.course(cid, name, course_code=code)
        b.assessment(aid, "Exam", cid, weight=(weights or {}).get(code, "100"))
    dump = write_dump(sid, b.build(), {
        "schema_version": 1, "dump_id": sid, "programme_id": record, "label": "synth",
        "academic_year": year, "status": "complete",
        "started_at": f"{sid[:4]}-{sid[4:6]}-01T00:00:00+00:00",
        "finished_at": f"{sid[:4]}-{sid[4:6]}-01T00:00:30+00:00",
        "programme": {"id": record, "name": programme},
        "curricula": [], "counts": {}, "requests": [], "errors": []})
    if validate:
        dump.write_validation(run_validation(dump))
    return dump


A = "20260101T000000Z__programme-100__a"
B = "20270101T000000Z__programme-100__b"
Q = "20270201T000000Z__programme-200__q"


def test_an_added_course_has_a_detail_page_behind_its_link(client):
    _store(A, "2025-2026", {"OLD-1": "Old course"})
    _store(B, "2026-2027", {"OLD-1": "Old course", "NEW-1": "New course"})
    link = f"/courses/NEW-1/diff?a={A}&b={B}"
    assert link.replace("&", "&amp;") in client.get(f"/compare?a={A}&b={B}").text \
        or link in client.get(f"/compare?a={A}&b={B}").text
    page = client.get(link)
    assert page.status_code == 200
    assert "Cannot build this diff" not in page.text
    assert "course not in this snapshot" in page.text
    assert '<span class="chip fail">missing</span>' in page.text
    api = _api(client, f"/api/v1/courses/NEW-1/diff?a={A}&b={B}")
    assert api.status_code == 200
    assert api.json()["data"]["a"]["present"] is False
    assert "course not present" in client.get(f"/courses/NEW-1/diff.md?a={A}&b={B}").text


def test_a_pair_that_holds_the_course_on_neither_side_is_refused_everywhere(client):
    _store(A, "2025-2026", {"OLD-1": "Old course"})
    _store(B, "2026-2027", {"OLD-1": "Old course"})
    _store(Q, "2026-2027", {"NEW-1": "New course"}, programme="Programme Q", record="200")
    page = client.get(f"/courses/NEW-1/diff?a={A}&b={B}")
    assert "Neither of these snapshots contains this course" in page.text
    assert _api(client, f"/api/v1/courses/NEW-1/diff?a={A}&b={B}").status_code == 400
    unknown = client.get(f"/courses/NEW-1/diff?a={A}&b=20990101T000000Z__programme-1__x")
    assert "Pick two snapshots" in unknown.text


def test_every_view_says_when_only_the_first_of_two_same_coded_courses_is_compared(client):
    _store(A, "2025-2026", {"DUP-1": "Course Dup A"})
    b = ModelBuilder()
    b.course("201", "Course Dup A", course_code="DUP-1")
    b.course("202", "Course Dup B", course_code="dup-1")
    write_dump(B, b.build(), {"dump_id": B, "programme_id": "100", "status": "complete",
                              "academic_year": "2026-2027",
                              "started_at": "2027-01-01T00:00:00+00:00",
                              "programme": {"id": "100", "name": "Test Programme"}})
    notice = "holds more than one course with the code"
    assert notice in client.get(f"/courses/DUP-1/diff?a={A}&b={B}").text
    assert notice in client.get(f"/courses/DUP-1/diff.md?a={A}&b={B}").text
    data = _api(client, f"/api/v1/courses/DUP-1/diff?a={A}&b={B}").json()["data"]
    assert data["a"]["duplicate_code"] is False and data["b"]["duplicate_code"] is True


def test_the_default_pair_stays_within_one_programme(client):
    _store(A, "2025-2026", {"SH-01": "Shared course"})
    _store(B, "2026-2027", {"SH-01": "Shared course"})
    _store(Q, "2025-2026", {"SH-01": "Shared course"}, programme="Programme Q", record="200")
    snaps = diff.snapshots_with_course("SH-01")
    assert diff.default_diff_pair(snaps) == (A, B)
    page = client.get("/courses/SH-01/diff").text
    assert "different programmes" not in page
    crossed = client.get(f"/courses/SH-01/diff?a={Q}&b={B}").text
    assert '<span class="chip warn">different programmes</span>' in crossed
    assert "**Different programmes.**" in client.get(
        f"/courses/SH-01/diff.md?a={Q}&b={B}").text
    assert _api(client, f"/api/v1/courses/SH-01/diff?a={Q}&b={B}").json()[
        "data"]["same_programme"] is False


def test_a_lone_snapshot_of_the_newest_programme_is_compared_with_itself(tmp_data):
    _store(A, "2025-2026", {"SH-01": "Shared course"})
    _store(Q, "2026-2027", {"SH-01": "Shared course"}, programme="Programme Q", record="200")
    assert diff.default_diff_pair(diff.snapshots_with_course("SH-01")) == (Q, Q)


def test_last_years_verdict_is_not_taken_from_another_programme(tmp_data):
    from app.web.views.findings import _prev_year_verdicts
    _store(Q, "2025-2026", {"SH-01": "Shared course"}, programme="Programme Q",
           record="200", weights={"SH-01": "90"}, validate=True)
    _store(B, "2026-2027", {"SH-01": "Shared course"}, validate=True)
    assert _prev_year_verdicts("SH-01", "2026-2027", programme="Programme P") is None
    assert _prev_year_verdicts("SH-01", "2026-2027", programme="Programme Q")[
        ("R06", "")] == "warn"


def test_course_links_survive_a_code_with_url_characters(client):
    _store(A, "2025-2026", {"C#3": "Hash course", "D?4": "Query course"})
    _store(B, "2026-2027", {"C#3": "Hash course", "D?4": "Query course"})
    pages = client.get("/courses").text + client.get(f"/compare?a={A}&b={B}").text
    assert "/courses/C%233" in pages and "/courses/D%3F4" in pages
    assert "/courses/C#3" not in pages and "/courses/D?4" not in pages
    for code in ("C%233", "D%3F4"):
        assert client.get(f"/courses/{code}").status_code == 200
        assert client.get(f"/courses/{code}/diff?a={A}&b={B}").status_code == 200


def test_a_goal_assessed_but_not_declared_has_a_column_in_the_matrix(tmp_data):
    from app.validation.context import ModelContext

    def model(extra_goal: bool) -> dict:
        b = ModelBuilder()
        b.goal("99001", "A-1", "Explain")
        b.goal("99002", "B-1", "Belongs to another course")
        b.course("201", "Course Alpha", goals=["99001"], course_code="DEMO-01")
        b.assessment("301", "Exam", "201", weight="100",
                     goals=["99001", "99002"] if extra_goal else ["99001"])
        return b.build()

    old, new = model(False), model(True)
    matrix = diff.course_coupling_diff(
        ModelContext(old), record_of(old, "201"),
        ModelContext(new), record_of(new, "201"))["assessments"]
    assert matrix["columns"] == ["A-1", "B-1 (not a goal of this course)"]
    assert matrix["rows"][0]["cells"] == {
        "A-1": "coupled", "B-1 (not a goal of this course)": "added"}


def test_markdown_cells_keep_goals_apart_and_link_nothing():
    assert diff.md_escape("see https://x.example/a and www.x.example") == \
        "see https\\://x.example/a and www\\.x.example"
    assert diff.md_escape("$x^2$ a@b.example") == "\\$x^2\\$ a\\@b.example"
    field = {"a_value": "A-1 — Explain\nA-2 — Apply\n", "b_value": "",
             "a_goals": [{"abbr": "A-1", "text": "Explain"}], "b_goals": []}
    assert diff._md_value(field, "a") == "A-1 — Explain; A-2 — Apply"
    prose = {"a_value": "Line one\nline two", "b_value": ""}
    assert diff._md_value(prose, "a") == "Line one line two"


def test_a_flash_message_reaches_a_course_whose_code_has_url_characters(client):
    _store(A, "2025-2026", {"C#3": "Hash course"}, weights={"C#3": "90"}, validate=True)
    r = client.post(f"/dumps/{A}/overrides", data={
        "rule_id": "R06", "course_code": "C#3", "finding_key": "", "active": "1",
        "next": "/courses/C%233?ay=2025-2026"})
    assert r.status_code == 303
    assert "marked OK" in client.get(r.headers["location"]).text


def test_a_compare_link_on_the_course_page_keeps_both_of_its_snapshots(client):
    _store(B, "2026-2027", {"SH-01": "Shared course"})
    _store(Q, "2025-2026", {"SH-01": "Shared course"}, programme="Programme Q", record="200")
    by_id = {s["snapshot_id"]: s for s in diff.snapshots_with_course("SH-01")}
    assert diff.ordered_pair(by_id[Q], by_id[B]) == (Q, B)
    assert diff.ordered_pair(by_id[B], by_id[Q]) == (Q, B)
    page = client.get("/courses/SH-01").text
    assert f"a={Q}&amp;b={B}" in page or f"a={Q}&b={B}" in page


def test_two_snapshots_without_a_programme_name_are_not_called_different(tmp_data):
    for sid, year in ((A, "2025-2026"), (B, "2026-2027")):
        b = ModelBuilder(name="")
        b.course("201", "Course Alpha", course_code="DEMO-01")
        write_dump(sid, b.build(), {"dump_id": sid, "programme_id": "100",
                                    "status": "complete", "academic_year": year,
                                    "started_at": f"{sid[:4]}-01-01T00:00:00+00:00"})
    assert diff.snapshot_pair_diff(A, B)["same_programme"] is True
    assert diff.course_diff("DEMO-01", A, B)["same_programme"] is True
