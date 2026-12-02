from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import diff
from builders import ModelBuilder
from conftest import write_dump

SNAP_A = "20260101T000000Z__programme-100__ga"
SNAP_B = "20270101T000000Z__programme-100__gb"

NASTY = 'Explain "risk" & <danger> in a practical context'


def _model(*, b_side: bool) -> dict:
    b = ModelBuilder()
    b.goal("99001", "G-1", NASTY)
    b.goal("99002", "G-2", "")
    b.course("201", "Course Alpha", goals=["99001", "99002"], course_code="DEMO-99",
             block="2" if b_side else "1")
    b.assessment("301", "Exam", "201", goals=["99001"], weight="100")
    return b.build()


@pytest.fixture
def two_snapshots(tmp_data):
    write_dump(SNAP_A, _model(b_side=False))
    write_dump(SNAP_B, _model(b_side=True))
    from app.main import app
    return TestClient(app)


def test_goal_rows_carry_both_sides_as_plain_text(tmp_data):
    write_dump(SNAP_A, _model(b_side=False))
    write_dump(SNAP_B, _model(b_side=True))
    d = diff.course_diff("DEMO-99", SNAP_A, SNAP_B)
    row = next(f for f in d["fields"] if f["field_key"] == "course_goals")
    assert row["a_goals"] == row["b_goals"] == [
        {"abbr": "G-1", "text": NASTY},
        {"abbr": "G-2", "text": ""},
    ]
    assert "<danger>" in row["a_goals"][0]["text"]
    block = next(f for f in d["fields"] if f["field_key"] == "teaching_block")
    assert block["a_goals"] == [] and block["b_goals"] == []


def test_assessment_goal_rows_carry_labels(tmp_data):
    write_dump(SNAP_A, _model(b_side=False))
    write_dump(SNAP_B, _model(b_side=True))
    d = diff.course_diff("DEMO-99", SNAP_A, SNAP_B)
    for entry in d["assessments_diff"]:
        row = next(f for f in entry["fields"] if f["field"] == "assessed goals")
        assert row["a_goals"] == [{"abbr": "G-1", "text": NASTY}]


def test_page_renders_label_with_escaped_title(two_snapshots):
    r = two_snapshots.get(f"/courses/DEMO-99/diff?a={SNAP_A}&b={SNAP_B}&all=1")
    assert r.status_code == 200
    assert ('title="Explain &#34;risk&#34; &amp; &lt;danger&gt; in a practical '
            'context">G-1</span>') in r.text
    assert NASTY not in r.text
    assert '<span class="goal-label plain">G-2</span>' in r.text
    assert "None" not in r.text


def test_word_marks_are_present_on_a_changed_row(two_snapshots):
    r = two_snapshots.get(f"/courses/DEMO-99/diff?a={SNAP_A}&b={SNAP_B}")
    assert r.status_code == 200
    assert '<del class="w-del">' in r.text and '<ins class="w-ins">' in r.text
