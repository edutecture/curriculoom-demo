from __future__ import annotations

from app.validation import cells
from app.validation.context import ModelContext
from app.validation.cells import as_text
from builders import DEFS, ModelBuilder
from conftest import long_text_body as _body, long_text_para as _para


def test_long_text_state_distinguishes_unfetched_from_blank():
    b = ModelBuilder()
    b.course("201", "Unfetched")
    b.set_long_text("201", "session_overview", exists=True)
    b.course("202", "Genuinely blank")
    b.set_long_text("202", "session_overview", exists=False)
    b.course("203", "Fetched and blank")
    b.set_long_text("203", "session_overview", exists=True, fetched=True)
    b.course("204", "Filled")
    b.set_long_text("204", "session_overview", exists=True, fetched=True,
                   value="<p>Week 1 kickoff</p>")
    ctx = ModelContext(b.build())

    assert ctx.long_text_state(ctx.record("201"), "session_overview") == "not_fetched"
    assert ctx.long_text_state(ctx.record("202"), "session_overview") == "empty"
    assert ctx.long_text_state(ctx.record("203"), "session_overview") == "empty"
    assert ctx.long_text_state(ctx.record("204"), "session_overview") == "filled"


def test_long_text_state_defaults_to_empty_for_models_without_exists():
    b = ModelBuilder()
    b.course("201", "Legacy model")
    ctx = ModelContext(b.build())
    assert ctx.long_text_state(ctx.record("201"), "session_overview") == "empty"


def test_a_fetched_body_is_judged_on_its_text_not_its_node_tree():
    b = ModelBuilder()
    b.course("201", "Empty paragraph")
    b.set_long_text("201", "session_overview", exists=True, fetched=True,
                   value=_body(_para()))
    b.course("202", "Empty heading")
    b.set_long_text("202", "session_overview", exists=True, fetched=True,
                   value=_body({"type": "heading", "attrs": {"level": 2}}))
    b.course("203", "Real text")
    b.set_long_text("203", "session_overview", exists=True, fetched=True,
                   value=_body(_para(), _para("Week 1: kickoff")))
    ctx = ModelContext(b.build())

    assert ctx.long_text_state(ctx.record("201"), "session_overview") == "empty"
    assert ctx.long_text_state(ctx.record("202"), "session_overview") == "empty"
    assert ctx.long_text_state(ctx.record("203"), "session_overview") == "filled"
    assert ctx.text(ctx.record("203"), "session_overview") == "Week 1: kickoff"


def test_structural_keys_cover_the_prosemirror_labels():
    assert {"type", "attrs", "marks"} <= cells._PM_STRUCTURAL_KEYS


def test_as_text_never_renders_node_attrs_or_marks():
    assert as_text({"type": "heading", "attrs": {"level": 2}}) == ""
    assert as_text({"type": "tableCell",
                    "attrs": {"colspan": 1, "rowspan": 1, "colwidth": None}}) == ""
    assert as_text({"type": "image",
                    "attrs": {"src": "https://example.org/x.png", "alt": "x"}}) == ""
    assert as_text({"type": "text",
                    "marks": [{"type": "link",
                               "attrs": {"href": "https://example.org"}}]}) == ""


def test_as_text_reads_text_and_content_of_a_node():
    assert as_text({"type": "text", "text": "Bold",
                    "marks": [{"type": "strong"}]}) == "Bold"
    assert as_text({"type": "doc", "content": [
        {"type": "heading", "attrs": {"level": 1},
         "content": [{"type": "text", "text": "Week 1"}]},
        {"type": "paragraph", "content": [
            {"type": "text", "text": "Room", "marks": [{"type": "em"}]},
            {"type": "hard_break"},
            {"type": "text", "text": "B1.12"}]},
    ]}).split() == ["Week", "1", "Room", "B1.12"]


def test_as_text_on_a_spliced_body():
    out = as_text(_body({"type": "heading", "attrs": {"level": 3}},
                        _para("See the course page")))
    assert out == "See the course page"
    for leak in ("heading", "paragraph", DEFS["session_overview"][0],
                 DEFS["session_overview"][1],
                 "session_overview", "long-text", "True"):
        assert leak not in out


def test_as_text_fallback_join_skips_structural_keys():
    assert as_text({"marks": [{"type": "strong"}], "note": "kept"}) == "kept"
    assert as_text({"attrs": {"level": 2}, "a": "x"}) == "x"
