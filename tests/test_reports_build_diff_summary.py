from __future__ import annotations

import pytest
from test_reports_build_diff import DEMO_Y1, DEMO_Y2, _spec, demo_data  # noqa: F401 (fixture)

from app.reports import build, build_diff
from app.reports.spec import ReportSpec


def test_programme_summary_is_the_first_section(demo_data):
    doc = build.build(_spec())
    first = doc.sections[0]
    assert first.key == "programme-summary"
    assert first.title == "Programme summary"
    assert first.columns == ("Course", "Assessments", "Assessment details",
                             "Assessed goals", "Goal\u2013ILO links", "Goals",
                             "Fields")
    assert not first.blocks and not first.note


def test_programme_summary_covers_the_union_when_unrestricted(demo_data):
    doc = build.build(_spec())
    pair = build_diff._pair_courses(DEMO_Y1, DEMO_Y2)
    assert [r.cells[0] for r in doc.sections[0].rows] == \
        [e["code"] for e in pair]


def test_explicit_course_codes_restrict_the_summary(demo_data):
    doc = build.build(_spec(course_codes=("DEMO-01",)))
    assert [r.cells[0] for r in doc.sections[0].rows] == ["DEMO-01"]


def _fabricated_coupling() -> dict:
    return {
        "goals": {"columns": ["ILO-1", "ILO-2"],
                  "rows": [
                      {"label": "A-1", "status": "unchanged",
                       "cells": {"ILO-1": "coupled", "ILO-2": "added"}},
                      {"label": "A-2", "status": "unchanged",
                       "cells": {"ILO-1": "coupled", "ILO-2": ""}},
                      {"label": "A-9", "status": "removed",
                       "cells": {"ILO-1": "removed", "ILO-2": ""}},
                  ]},
        "assessments": {"columns": ["A-1", "A-2", "A-9"],
                        "rows": [
                            {"label": "Written Exam", "status": "unchanged",
                             "cells": {"A-1": "assessed", "A-2": "", "A-9": ""}},
                            {"label": "New Quiz", "status": "added",
                             "cells": {"A-1": "added", "A-2": "added",
                                       "A-9": ""}},
                        ]}}


def test_summary_counts_coupling_changes_when_no_field_moved(
        demo_data, monkeypatch):
    from app import diff as diff_mod
    real = diff_mod.course_diff

    def only_coupling(code, a, b):
        d = real(code, a, b)
        d["fields"] = [dict(f, changed=False) for f in d["fields"]]
        d["assessments_diff"] = []
        d["coupling"] = _fabricated_coupling()
        return d

    monkeypatch.setattr(diff_mod, "course_diff", only_coupling)
    doc = build.build(_spec(course_codes=("DEMO-01",)))
    row = doc.sections[0].rows[0]
    assert row.cells[0] == "DEMO-01"
    assert row.cells[1] == "1+"
    assert row.cells[2] == "\u2014"
    assert row.cells[3] == "2+"
    assert row.cells[4] == "1+ 1\u2212"
    assert row.cells[5] == "1\u2212"
    assert row.cells[6] == "\u2014"
    assert row.change_kind == "changed"


def test_an_entirely_added_course_is_tagged_and_counts_fully(
        demo_data, monkeypatch):
    from app import diff as diff_mod

    def fake_pair(a, b):
        return [{"code": "DEMO-NEW", "name": "New Course", "status": "added",
                 "changes": 0}]

    def fake_course_diff(code, a, b):
        return {"code": code,
                "fields": [{"changed": True}, {"changed": True}],
                "coupling": {
                    "goals": {"columns": ["ILO-1"], "rows": [
                        {"label": "G-1", "status": "added",
                         "cells": {"ILO-1": "added"}}]},
                    "assessments": {"columns": ["G-1"], "rows": [
                        {"label": "Exam", "status": "added",
                         "cells": {"G-1": "added"}}]}}}

    monkeypatch.setattr(build_diff, "_pair_courses", fake_pair)
    monkeypatch.setattr(diff_mod, "course_diff", fake_course_diff)
    doc = build.build(_spec(course_codes=("DEMO-NEW",)))
    row = doc.sections[0].rows[0]
    assert row.cells[0] == "DEMO-NEW +"
    assert row.change_kind == "added"
    assert row.cells[1:] == ("1+", "\u2014", "1+", "1+", "1+", "2")


def test_programme_summary_shows_a_changed_assessment_detail(demo_data, monkeypatch):
    from app import diff as diff_mod
    real = diff_mod.course_diff

    def only_weights(code, a, b):
        d = real(code, a, b)
        d["fields"] = [dict(f, changed=False) for f in d["fields"]]
        d["coupling"] = {"goals": {"columns": [], "rows": []},
                         "assessments": {"columns": [], "rows": []}}
        d["assessments_diff"] = [
            {"name": "Exam", "status": "changed", "fields": []},
            {"name": "Paper", "status": "changed", "fields": []},
            {"name": "Quiz", "status": "added", "fields": []}]
        return d

    monkeypatch.setattr(diff_mod, "course_diff", only_weights)
    doc = build.build(_spec(course_codes=("DEMO-01",)))
    row = doc.sections[0].rows[0]
    assert doc.sections[0].columns[2] == "Assessment details"
    assert row.cells[2] == "2"


def test_a_section_with_changed_links_only_does_not_say_nothing_changed(
        demo_data, monkeypatch):
    from app import diff as diff_mod
    real = diff_mod.course_diff

    def only_coupling(code, a, b):
        d = real(code, a, b)
        d["fields"] = [dict(f, changed=False) for f in d["fields"]]
        d["assessments_diff"] = []
        d["coupling"] = _fabricated_coupling()
        return d

    monkeypatch.setattr(diff_mod, "course_diff", only_coupling)
    monkeypatch.setattr(build_diff, "_pair_courses", lambda a, b: [
        {"code": "DEMO-01", "name": "Foundations", "status": "changed", "changes": 1}])
    doc = build.build(_spec(course_codes=("DEMO-01",)))
    section = next(s for s in doc.sections if s.key == "DEMO-01")
    assert section.note.startswith("No field changed")
    assert "connections shown above did" in section.note


def test_markdown_names_the_kind_of_change_of_each_field_row(demo_data):
    from app.reports.render_md import render
    md = render(build.build(_spec(course_codes=("DEMO-01",))))
    section = md.split("## DEMO-01", 1)[1]
    header = next(line for line in section.splitlines() if line.startswith("| Field"))
    assert header.rstrip().endswith("| Change |")
    assert "changed |" in section


def test_course_diff_runs_once_per_course(demo_data, monkeypatch):
    from app import diff as diff_mod
    calls: list[str] = []
    real = diff_mod.course_diff

    def counting(code, a, b):
        calls.append(code)
        return real(code, a, b)

    monkeypatch.setattr(diff_mod, "course_diff", counting)
    doc = build.build(_spec(course_codes=("DEMO-01",)))
    assert calls == ["DEMO-01"]
    assert doc.sections[0].rows[0].cells[0] == "DEMO-01"


def test_end_to_end_render_puts_the_programme_summary_first(demo_data):
    from app.reports.render_md import render as render_md
    from app.reports.render_typst import render as render_typst

    doc = build.build(_spec())
    md = render_md(doc)
    ps_at = md.index("## Programme summary")
    for section in doc.sections[1:]:
        assert ps_at < md.index(f"## {section.title}")

    typ = render_typst(doc)
    assert typ.index("#heading(level: 1)[Programme summary]") \
        < typ.index("#pagebreak()")


def test_a_selected_course_in_neither_snapshot_is_named_in_the_header(demo_data):
    doc = build.build(_spec(course_codes=("DEMO-01", "NOPE-1", "NOPE-2")))
    meta = dict(doc.meta)
    assert meta["Not in either snapshot"] == "2"
    assert "2 selected course(s) are in neither snapshot" in meta["Course selection"]
    assert {s.key for s in doc.sections} >= {"NOPE-1", "NOPE-2"}

    clean = dict(build.build(_spec(course_codes=("DEMO-01",))).meta)
    assert "Not in either snapshot" not in clean
    assert "neither snapshot" not in clean["Course selection"]


def test_a_whitespace_only_change_says_so_in_its_label():
    d = {"fields": [
        {"name": "Description", "changed": True, "whitespace_only": True,
         "a_value": "Some  text", "b_value": "Some text"},
        {"name": "Credits", "changed": True, "whitespace_only": False,
         "a_value": "5", "b_value": "6"}],
         "assessments_diff": [
        {"name": "Exam", "status": "changed", "fields": [
            {"field": "description", "changed": True, "whitespace_only": True,
             "a_value": "a\nb", "b_value": "a b"}]}]}
    section = build_diff._diff_section(_spec(), {"code": "C", "status": "changed"},
                                  ("A", "B"), d)
    labels = [r.cells[0] for r in section.rows]
    assert labels == ["Description (spaces or line breaks only)", "Credits",
                      "Assessment: Exam · description "
                      "(spaces or line breaks only)"]


@pytest.fixture
def two_programmes(demo_data, monkeypatch):
    from app import diff
    real = diff.snapshot_pair_diff

    def fake(a, b):
        pair = real(a, b)
        side = pair["b"] if b == DEMO_Y2 else pair["a"]
        side["programme"] = "Other Programme"
        pair["same_programme"] = False
        return pair

    monkeypatch.setattr(diff, "snapshot_pair_diff", fake)


def test_a_diff_across_programmes_names_both_and_warns(two_programmes):
    from app.reports import render_md, render_typst
    doc = build.build(_spec())
    a = dict(doc.meta)["Programme A"]
    assert a and a != "Other Programme"
    assert dict(doc.meta)["Programme B"] == "Other Programme"
    assert "Programme" not in dict(doc.meta)
    assert doc.title == f"Changes — {a} vs Other Programme"
    assert len(doc.warnings) == 1 and "different programmes" in doc.warnings[0]
    assert "> **Warning:** These two snapshots are of different programmes" \
        in render_md.render(doc)
    assert "[WARNING] These two snapshots are of different programmes" \
        in render_typst.render(doc)


def test_a_diff_within_one_programme_has_no_warning(demo_data):
    doc = build.build(_spec())
    assert doc.warnings == ()
    assert "Programme A" not in dict(doc.meta)
    assert doc.title == f"Changes — {dict(doc.meta)['Programme']}"


def test_the_programme_summary_prints_course_codes_without_brackets(
        demo_data, tmp_path):
    import shutil
    import subprocess

    from app.reports import compile as rcompile
    from app.reports import render_typst
    if not rcompile.typst_available() or shutil.which("pdftotext") is None:
        pytest.skip("needs typst and pdftotext")
    typ = tmp_path / "diff.typ"
    typ.write_text(render_typst.render(build.build(_spec())), encoding="utf-8")
    text = subprocess.run(["pdftotext", str(rcompile.compile_pdf(typ)), "-"],
                          capture_output=True, text=True, check=True).stdout
    assert "DEMO-01" in text
    assert "[DEMO-01]" not in text


def test_diff_report_says_when_a_snapshot_holds_a_code_twice(tmp_data):
    from app.reports import build, render_md
    from builders import ModelBuilder
    from conftest import write_dump

    def stored(sid, year, twice):
        b = ModelBuilder()
        b.goal("99001", "A-1", "Explain")
        b.goal("99002", "A-2", "Apply")
        b.course("201", "Course Dup A", course_code="DUP-1",
                 goals=["99001", "99002"] if twice else ["99001"])
        if twice:
            b.course("202", "Course Dup B", course_code="dup-1")
        dump = write_dump(sid, b.build(), {
            "dump_id": sid, "programme_id": "100", "status": "complete",
            "academic_year": year, "started_at": f"{sid[:4]}-01-01T00:00:00+00:00",
            "programme": {"id": "100", "name": "Test Programme"}})
        return dump

    a = stored("20260101T000000Z__programme-100__a", "2025-2026", False)
    b = stored("20270101T000000Z__programme-100__b", "2026-2027", True)
    doc = build.build(ReportSpec(kind="diff", snapshot_a=a.dump_id, snapshot_b=b.dump_id))
    (warning,) = doc.warnings
    assert "Snapshot B holds more than one course with the same code (DUP-1)" in warning
    text = render_md.render(doc)
    assert "> **Warning:** Snapshot B holds more than one course" in text
    assert "A-1 — Explain; A-2 — Apply" in text
