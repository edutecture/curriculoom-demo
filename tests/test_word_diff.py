from __future__ import annotations

from app import diff


def test_word_tokens_rejoin_to_the_input_exactly():
    for text in ["", "one", "one two", "  leading and trailing  ",
                 "line one\nline two\n", "tabs\there\tand\tthere"]:
        assert "".join(diff.word_tokens(text)) == text


def test_word_tokens_of_none_is_empty():
    assert diff.word_tokens(None) == []


def test_only_the_changed_word_is_marked():
    d = diff.word_diff("the quick brown fox jumps",
                       "the quick red fox jumps")
    assert d["truncated"] is False
    assert [t["op"] for t in d["old"]] == ["same", "del", "same"]
    assert [t["op"] for t in d["new"]] == ["same", "ins", "same"]
    assert d["old"][1]["text"].strip() == "brown"
    assert d["new"][1]["text"].strip() == "red"
    assert "".join(t["text"] for t in d["old"]) == "the quick brown fox jumps"
    assert "".join(t["text"] for t in d["new"]) == "the quick red fox jumps"


def test_identical_values_produce_no_marks():
    d = diff.word_diff("same words here", "same words here")
    assert [t["op"] for t in d["old"]] == ["same"]
    assert [t["op"] for t in d["new"]] == ["same"]
    assert d["truncated"] is False


def test_an_empty_old_side_is_all_insertion():
    d = diff.word_diff("", "brand new text")
    assert d["old"] == []
    assert [t["op"] for t in d["new"]] == ["ins"]
    assert d["new"][0]["text"] == "brand new text"


def test_an_empty_new_side_is_all_deletion():
    d = diff.word_diff("text that went away", "")
    assert [t["op"] for t in d["old"]] == ["del"]
    assert d["new"] == []


def test_both_empty_is_two_empty_sides():
    d = diff.word_diff("", "")
    assert d["old"] == [] and d["new"] == [] and d["truncated"] is False


def test_pure_insertion_in_the_middle_marks_only_the_insertion():
    d = diff.word_diff("alpha omega", "alpha beta gamma omega")
    assert [t["op"] for t in d["old"]] == ["same", "same"]
    assert [t["op"] for t in d["new"]] == ["same", "ins", "same"]
    assert d["new"][1]["text"].strip() == "beta gamma"


def test_appending_a_word_leaves_the_word_before_it_unmarked():
    d = diff.word_diff("Sit-down exam", "Sit-down exam online")
    assert [t["op"] for t in d["old"]] == ["same"]
    assert [(t["op"], t["text"].strip()) for t in d["new"]] == [
        ("same", "Sit-down exam"), ("ins", "online")]
    assert "".join(t["text"] for t in d["old"]) == "Sit-down exam"
    assert "".join(t["text"] for t in d["new"]) == "Sit-down exam online"


def test_dropping_the_last_word_marks_only_that_word():
    d = diff.word_diff("alpha beta gamma delta", "alpha beta gamma")
    assert [(t["op"], t["text"].strip()) for t in d["old"]] == [
        ("same", "alpha beta gamma"), ("del", "delta")]
    assert [t["op"] for t in d["new"]] == ["same"]


def test_a_huge_value_is_handed_back_unmarked_rather_than_diffed():
    big_a = " ".join(f"w{i}" for i in range(diff.MAX_DIFF_WORDS + 1))
    big_b = " ".join(f"x{i}" for i in range(diff.MAX_DIFF_WORDS + 1))
    d = diff.word_diff(big_a, big_b)
    assert d["truncated"] is True
    assert [t["op"] for t in d["old"]] == ["same"]
    assert [t["op"] for t in d["new"]] == ["same"]
    assert d["old"][0]["text"] == big_a
    assert d["new"][0]["text"] == big_b


def test_exactly_at_the_bound_still_diffs():
    a = " ".join(f"w{i}" for i in range(diff.MAX_DIFF_WORDS))
    b = a.replace("w0 ", "CHANGED ", 1)
    d = diff.word_diff(a, b)
    assert d["truncated"] is False
    assert any(t["op"] == "ins" for t in d["new"])


def test_the_bound_is_overridable_for_callers_that_know_better():
    d = diff.word_diff("a b c", "a b d", max_words=2)
    assert d["truncated"] is True


def test_markup_in_a_value_stays_literal_text():
    d = diff.word_diff("<b>bold</b> old", "<b>bold</b> new")
    joined = "".join(t["text"] for t in d["old"] + d["new"])
    assert "<b>bold</b>" in joined
    for token in d["old"] + d["new"]:
        assert set(token) == {"text", "op"}
        assert isinstance(token["text"], str)


import pytest                                   # noqa: E402
from fastapi.testclient import TestClient       # noqa: E402

from builders import ModelBuilder
from conftest import write_dump  # noqa: E402

SNAP_A = "20260101T000000Z__programme-100__a"
SNAP_B = "20270101T000000Z__programme-100__b"


@pytest.fixture
def client(tmp_data):
    from app.main import app
    return TestClient(app)


def _model(coordinators: str) -> dict:
    b = ModelBuilder()
    b.course("201", "Course Alpha", course_code="DEMO-99")
    b.set_field("201", "coordinators", coordinators)
    b.assessment("301", "Exam", "201", weight="100",
                 implementation="Individual", mandatory="Yes")
    return b.build()


def test_course_diff_field_rows_carry_word_tokens(tmp_data):
    write_dump(SNAP_A, model=_model("Alice Smith and Bob Jones"))
    write_dump(SNAP_B, model=_model("Alice Smith and Carol Jones"))
    d = diff.course_diff("DEMO-99", SNAP_A, SNAP_B)
    row = next(f for f in d["fields"] if f["field_key"] == "coordinators")
    assert row["changed"] is True
    assert row["diff_truncated"] is False
    assert [t["op"] for t in row["a_tokens"]] == ["same", "del", "same"]
    assert [t["op"] for t in row["b_tokens"]] == ["same", "ins", "same"]
    assert row["a_tokens"][1]["text"].strip() == "Bob"
    assert row["b_tokens"][1]["text"].strip() == "Carol"


def test_unchanged_field_rows_get_one_plain_token_per_side(tmp_data):
    write_dump(SNAP_A, model=_model("Alice Smith"))
    write_dump(SNAP_B, model=_model("Alice Smith"))
    d = diff.course_diff("DEMO-99", SNAP_A, SNAP_B)
    row = next(f for f in d["fields"] if f["field_key"] == "coordinators")
    assert row["changed"] is False
    assert [t["op"] for t in row["a_tokens"]] == ["same"]
    assert [t["op"] for t in row["b_tokens"]] == ["same"]


def test_empty_side_produces_no_tokens_at_all(tmp_data):
    write_dump(SNAP_A, model=_model(""))
    write_dump(SNAP_B, model=_model("Now filled in"))
    d = diff.course_diff("DEMO-99", SNAP_A, SNAP_B)
    row = next(f for f in d["fields"] if f["field_key"] == "coordinators")
    assert row["a_tokens"] == []
    assert [t["op"] for t in row["b_tokens"]] == ["ins"]


def test_diff_page_marks_the_changed_words_only(client, tmp_data):
    write_dump(SNAP_A, model=_model("Alice Smith and Bob Jones"))
    write_dump(SNAP_B, model=_model("Alice Smith and Carol Jones"))
    r = client.get(f"/courses/DEMO-99/diff?a={SNAP_A}&b={SNAP_B}")
    assert r.status_code == 200
    assert '<del class="w-del">Bob ' in r.text
    assert '<ins class="w-ins">Carol ' in r.text
    assert '<del class="w-del">Alice' not in r.text
    assert '<ins class="w-ins">Alice' not in r.text


def test_diff_page_escapes_markup_inside_a_mark(client, tmp_data):
    write_dump(SNAP_A, model=_model("safe <script>alpha</script> tail"))
    write_dump(SNAP_B, model=_model("safe <script>beta</script> tail"))
    r = client.get(f"/courses/DEMO-99/diff?a={SNAP_A}&b={SNAP_B}")
    assert r.status_code == 200
    assert "<script>alpha</script>" not in r.text
    assert "&lt;script&gt;alpha&lt;/script&gt;" in r.text


def test_diff_page_says_so_when_a_value_was_too_big_to_mark(client, tmp_data):
    big_a = " ".join(f"w{i}" for i in range(diff.MAX_DIFF_WORDS + 5))
    big_b = " ".join(f"x{i}" for i in range(diff.MAX_DIFF_WORDS + 5))
    write_dump(SNAP_A, model=_model(big_a))
    write_dump(SNAP_B, model=_model(big_b))
    r = client.get(f"/courses/DEMO-99/diff?a={SNAP_A}&b={SNAP_B}")
    assert r.status_code == 200
    assert "too long to mark word by word" in r.text
    assert 'class="diff-changed"' in r.text
