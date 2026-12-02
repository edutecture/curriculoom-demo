from __future__ import annotations

import pytest

from app.validation.context import ModelContext
from app.validation.cells import as_text, is_filled
from builders import DEFS, ModelBuilder, outline_row_of


@pytest.mark.parametrize("value,expected", [
    (None, False), ("", False), ("   \n\t", False), ([], False), ({}, False),
    ("x", True), (["a"], True), ({"k": 1}, True),
    (0, True),
    (False, True),
    ("0", True),
])
def test_is_filled(value, expected):
    assert is_filled(value) is expected


def test_as_text_none_and_plain():
    assert as_text(None) == ""
    assert as_text("hello") == "hello"


def test_as_text_strips_tags_and_nbsp():
    assert as_text("<p>Hi&nbsp;there</p>") == "Hi there"
    assert as_text("<div><b>a</b> b</div>").split() == ["a", "b"]


def test_as_text_document_dicts():
    assert as_text({"content": "<b>x</b>"}) == "x"
    assert as_text({"html": "<p>hi</p>"}) == "hi"
    assert as_text({"a": "x", "b": "y"}).split() == ["x", "y"]
    assert as_text(["a", {"text": "b"}]).split() == ["a", "b"]
    assert as_text(42) == "42"


def test_as_text_minimal_body():
    assert as_text({"type": "doc", "content": [
        {"type": "paragraph", "content": [{"type": "text", "text": "See the course page"}]}],
    }) == "See the course page"


def test_as_text_contentless_nodes_are_empty():
    assert as_text({"type": "paragraph"}) == ""
    assert as_text({"type": "hard_break"}) == ""
    assert as_text([
        {"type": "paragraph"},
        {"type": "paragraph", "content": [{"type": "text", "text": "As we are…"}]},
    ]) == "As we are…"


def test_as_text_body_with_nested_empty_paragraph():
    out = as_text({"type": "doc", "content": [
        {"type": "paragraph"},
        {"type": "paragraph", "content": [{"type": "text", "text": "Body"}]},
    ]})
    assert out == "Body"
    assert "paragraph" not in out


def test_as_text_regression_guards():
    assert as_text({"a": "x", "b": "y"}) == "x y"
    assert as_text("plain") == "plain"
    assert as_text(["a", "b"]) == "a b"
    assert as_text(None) == ""


@pytest.fixture
def ctx() -> ModelContext:
    b = ModelBuilder()
    b.goal("99001", "G1", "Explain")
    b.course("201", "Course Alpha", goals=["99001"], course_code="DEMO-01")
    b.assessment("301", "Exam", "201", weight="40", mandatory="Yes",
                 resit="No", implementation="Individual")
    b.assessment("302", "Project", "201", weight="12,5", mandatory="YES",
                 implementation=["Individual", "Group"])
    b.assessment("303", "Quiz", "201", weight="", mandatory="Perhaps")
    b.assessment("304", "Essay", "201", weight="x")
    return ModelContext(b.build())


def test_is_yes(ctx):
    a1, a2, a3, a4 = (ctx.record(i) for i in ("301", "302", "303", "304"))
    assert ctx.is_yes(a1, "mandatory_for_final_grade") is True
    assert ctx.is_yes(a1, "resit_opportunity") is False
    assert ctx.is_yes(a2, "mandatory_for_final_grade") is True
    assert ctx.is_yes(a3, "mandatory_for_final_grade") is None
    assert ctx.is_yes(a4, "mandatory_for_final_grade") is None


def test_is_yes_both_yes_and_no_is_ambiguous_none():
    b = ModelBuilder()
    b.course("201", "Course Alpha")
    b.assessment("301", "A1", "201", mandatory=["Yes", "No"])
    b.assessment("302", "A2", "201", mandatory=["Yes", "No"])
    ctx = ModelContext(b.build())
    assert ctx.is_yes(ctx.record("301"), "mandatory_for_final_grade") is None
    assert ctx.is_yes(ctx.record("302"), "mandatory_for_final_grade") is None


def test_number(ctx):
    assert ctx.number(ctx.record("301"), "assessment_weight_percent") == 40.0
    assert ctx.number(ctx.record("302"), "assessment_weight_percent") == 12.5
    assert ctx.number(ctx.record("303"), "assessment_weight_percent") is None
    assert ctx.number(ctx.record("304"), "assessment_weight_percent") is None
    assert ctx.number(ctx.record("301"), "course_credits") is None


def test_number_strips_percent_and_whitespace():
    b = ModelBuilder()
    b.course("201", "Course Alpha")
    b.assessment("301", "A1", "201", weight="40%")
    b.assessment("302", "A2", "201", weight="50 %")
    b.assessment("303", "A3", "201", weight=" 40 ")
    b.assessment("304", "A4", "201", weight="12,5 %")
    b.assessment("305", "A5", "201", weight="%")
    b.assessment("306", "A6", "201", weight="4 0")
    ctx = ModelContext(b.build())
    assert ctx.number(ctx.record("301"), "assessment_weight_percent") == 40.0
    assert ctx.number(ctx.record("302"), "assessment_weight_percent") == 50.0
    assert ctx.number(ctx.record("303"), "assessment_weight_percent") == 40.0
    assert ctx.number(ctx.record("304"), "assessment_weight_percent") == 12.5
    assert ctx.number(ctx.record("305"), "assessment_weight_percent") is None
    assert ctx.number(ctx.record("306"), "assessment_weight_percent") == 40.0


@pytest.mark.parametrize("raw, want", [
    (None, ("missing", None)),
    ("", ("missing", None)),
    ("   ", ("missing", None)),
    ("40", ("number", 40.0)),
    (" 12,5 % ", ("number", 12.5)),
    ("+7.", ("number", 7.0)),
    (".5", ("number", 0.5)),
    ("-10", ("number", -10.0)),
    (40, ("number", 40.0)),
    ("%", ("invalid", None)),
    ("oops", ("invalid", None)),
    ("4%0", ("invalid", None)),
    ("40%%", ("invalid", None)),
    ("1e2", ("invalid", None)),
    ("1_0", ("invalid", None)),
    ("Infinity", ("invalid", None)),
    ("nan", ("invalid", None)),
    ("9" * 400, ("invalid", None)),
    (float("inf"), ("invalid", None)),
    (True, ("invalid", None)),
    (["40"], ("invalid", None)),
])
def test_number_state_tells_missing_from_unreadable(raw, want):
    b = ModelBuilder()
    b.course("201", "Course Alpha")
    b.assessment("301", "A1", "201", weight=raw)
    ctx = ModelContext(b.build())
    record = ctx.record("301")
    assert ctx.number_state(record, "assessment_weight_percent") == want
    assert ctx.number(record, "assessment_weight_percent") == want[1]


def test_labels_and_has_label(ctx):
    a2 = ctx.record("302")
    assert ctx.labels(a2, "assessment_implementation") == ["Individual", "Group"]
    assert ctx.has_label(a2, "assessment_implementation", "INDIVIDUAL")
    assert not ctx.has_label(a2, "assessment_implementation", "Indiv")
    assert ctx.has_label(a2, "assessment_implementation", "indiv", substring=True)


def test_group_winners_prefers_non_repeat_twin():
    b = ModelBuilder()
    b.course("201", "Course Alpha", is_repeat=True)
    b.course("202", "Course Alpha", is_repeat=False)
    b.course("203", "Course Beta")
    ctx = ModelContext(b.build())
    assert len(ctx.courses()) == 3
    winners = {c["id"] for c in ctx.group_winners()}
    assert winners == {"202", "203"}


def test_group_winners_twin_tie_broken_by_lowest_id():
    b = ModelBuilder()
    b.course("205", "Course Gamma")
    b.course("204", "Course Gamma")
    outline_row_of(b.model, "205")["copied_from"] = "204"
    ctx = ModelContext(b.build())
    assert [c["id"] for c in ctx.group_winners()] == ["204"]


def test_group_winners_keeps_distinct_same_name_courses():
    b = ModelBuilder()
    b.course("205", "Distinct Twin Name")
    b.course("204", "Distinct Twin Name")
    ctx = ModelContext(b.build())
    assert [c["id"] for c in ctx.group_winners()] == ["204", "205"]


def test_assessments_of_uses_ancestors(small_model):
    ctx = ModelContext(small_model)
    alpha, beta = ctx.record("201"), ctx.record("202")
    assert [a["id"] for a in ctx.assessments_of(alpha)] == ["301", "302"]
    assert [a["id"] for a in ctx.assessments_of(beta)] == ["303", "304", "305"]
    assert ctx.course_of(ctx.record("303"))["id"] == "202"


def test_assessments_of_nested_sub_course_owns_its_assessments():
    b = ModelBuilder()
    b.course("201", "Outer Course")
    b.course("210", "Inner Course", parent="201")
    b.assessment("301", "Outer exam", "201")
    b.assessment("302", "Inner exam", "210")
    ctx = ModelContext(b.build())
    assert [a["id"] for a in ctx.assessments_of(ctx.record("201"))] == ["301"]
    assert [a["id"] for a in ctx.assessments_of(ctx.record("210"))] == ["302"]
    assert ctx.course_of(ctx.record("302"))["id"] == "210"
    assert ctx.course_of(ctx.record("301"))["id"] == "201"


def test_goal_ids_and_goal_label(small_model):
    ctx = ModelContext(small_model)
    assert ctx.course_goal_ids(ctx.record("201")) == ["99001", "99002"]
    assert ctx.assessed_goal_ids(ctx.record("301")) == ["99001"]
    assert ctx.goal_label("99001").startswith("A-1")
    assert ctx.goal_label("424242") == "goal 424242 (not in this snapshot)"


def test_required_missing_reports_empty_required_fields():
    b = ModelBuilder()
    b.course("201", "Course Alpha", course_code=None)
    ctx = ModelContext(b.build())
    assert ctx.required_missing(ctx.record("201")) == ["course_code"]


def test_required_missing_skips_invisible_and_headers():
    b = ModelBuilder()
    b.course("201", "Course Alpha", course_code=None, invisible=("course_code",))
    ctx = ModelContext(b.build())
    assert ctx.required_missing(ctx.record("201")) == []


def test_required_missing_ok_when_filled():
    b = ModelBuilder()
    b.course("201", "Course Alpha", course_code="DEMO-01")
    ctx = ModelContext(b.build())
    assert ctx.required_missing(ctx.record("201")) == []


def test_tooltip_resolution(small_model):
    ctx = ModelContext(small_model)
    course = ctx.record("201")
    assert ctx.tooltip(course, "course_code") == DEFS["course_code"][4]
    assert ctx.tooltip(course, "name") == ""


def test_strip_tags_matches_the_old_regex_on_odd_input():
    import random
    import re
    from app.validation.cells import _strip_tags
    old = re.compile(r"<[^>]+>")
    rng = random.Random(7)
    for _ in range(3000):
        s = "".join(rng.choice("<>ab \n&") for _ in range(rng.randint(0, 14)))
        assert _strip_tags(s) == old.sub(" ", s), repr(s)


def test_as_text_turns_nbsp_between_tags_into_space():
    assert as_text("<p>one</p>&nbsp;<b>two</b>") == "one   two"


def test_as_text_is_fast_on_hostile_input_and_capped():
    import time
    from app.validation.cells import MAX_TEXT_CHARS
    hostile = "<" * 2_000_000
    t0 = time.perf_counter()
    out = as_text(hostile)
    assert time.perf_counter() - t0 < 2
    assert len(out) <= MAX_TEXT_CHARS
    assert len(as_text("a" * (MAX_TEXT_CHARS + 500))) == MAX_TEXT_CHARS
