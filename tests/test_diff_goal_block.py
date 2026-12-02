from __future__ import annotations

import time

from app import diff
from app.validation.context import ModelContext
from builders import ModelBuilder
from conftest import write_dump

SNAP_A = "20260101T000000Z__programme-100__a"
SNAP_B = "20270101T000000Z__programme-100__b"


def _model(goal_texts: dict, *, course_goals=None, assessed=None) -> dict:
    b = ModelBuilder()
    for gid, (abbr, text) in goal_texts.items():
        b.goal(gid, abbr, text)
    ids = list(course_goals if course_goals is not None else goal_texts)
    b.course("201", "Course Alpha", course_code="DEMO-99", goals=ids)
    b.assessment("301", "Exam", "201", weight="100",
                 goals=list(assessed if assessed is not None else ids))
    return b.build()


def _goals_row(d: dict) -> dict:
    return next(f for f in d["fields"] if f["field_key"] == "course_goals")


def test_a_rewritten_goal_is_a_change_with_word_marks(tmp_data):
    write_dump(SNAP_A, model=_model({"99001": ("DEMO-99-1", "Explain the core model"),
                                     "99002": ("DEMO-99-2", "Apply the methods")}))
    write_dump(SNAP_B, model=_model({"98001": ("DEMO-99-1", "Critically assess the core model"),
                                     "98002": ("DEMO-99-2", "Apply the methods")}))
    d = diff.course_diff("DEMO-99", SNAP_A, SNAP_B)
    row = _goals_row(d)
    assert row["changed"] is True
    assert row["a_value"] == ("DEMO-99-1 — Explain the core model\n"
                              "DEMO-99-2 — Apply the methods\n")
    deleted = "".join(t["text"] for t in row["a_tokens"] if t["op"] == "del")
    inserted = "".join(t["text"] for t in row["b_tokens"] if t["op"] == "ins")
    assert "Explain" in deleted and "DEMO-99-1" not in deleted
    assert "Critically assess" in inserted
    assert "Apply" not in deleted + inserted
    row_pair = diff.snapshot_pair_diff(SNAP_A, SNAP_B)["courses"][0]
    assert row_pair["status"] == "changed" and row_pair["changes"] >= 1


def test_a_removed_goal_reads_as_one_whole_line(tmp_data):
    write_dump(SNAP_A, model=_model({"99001": ("DEMO-99-1", "Explain"),
                                     "99002": ("DEMO-99-2", "Apply"),
                                     "99003": ("DEMO-99-3", "Reflect")}))
    write_dump(SNAP_B, model=_model({"98001": ("DEMO-99-1", "Explain"),
                                     "98003": ("DEMO-99-3", "Reflect")}))
    row = _goals_row(diff.course_diff("DEMO-99", SNAP_A, SNAP_B))
    deleted = [t["text"] for t in row["a_tokens"] if t["op"] == "del"]
    assert deleted == ["DEMO-99-2 — Apply\n"]
    assert not any(t["op"] == "ins" for t in row["b_tokens"])


def test_an_unchanged_goal_cell_is_unchanged(tmp_data):
    goals = {"99001": ("DEMO-99-1", "Explain"), "99002": ("DEMO-99-2", "Apply")}
    write_dump(SNAP_A, model=_model(goals))
    write_dump(SNAP_B, model=_model({"8" + k[1:]: v for k, v in goals.items()}))
    assert _goals_row(diff.course_diff("DEMO-99", SNAP_A, SNAP_B))["changed"] is False


def test_a_goal_missing_from_the_dump_degrades_to_its_label():
    m = _model({"99001": ("DEMO-99-1", "Explain")}, course_goals=["99001", "97777"])
    ctx = ModelContext(m)
    value = diff.resolve_value(ctx, diff.find_course(m, "DEMO-99"), "course_goals")
    assert value == "DEMO-99-1 — Explain\ngoal 97777 (not in this snapshot)\n"


def test_assessed_goals_stay_a_set_with_wording(tmp_data):
    goals = {"99001": ("DEMO-99-1", "Explain"), "99002": ("DEMO-99-2", "Apply")}
    write_dump(SNAP_A, model=_model(goals, assessed=["99001", "99002"]))
    write_dump(SNAP_B, model=_model(goals, assessed=["99002", "99001"]))
    d = diff.course_diff("DEMO-99", SNAP_A, SNAP_B)
    assert d["assessments_diff"] == []
    write_dump(SNAP_B, model=_model({"99001": ("DEMO-99-1", "Explain"),
                                     "99002": ("DEMO-99-2", "Apply it")},
                                    assessed=["99002", "99001"]))
    d = diff.course_diff("DEMO-99", SNAP_A, SNAP_B)
    field = next(f for f in d["assessments_diff"][0]["fields"]
                 if f["field"] == "assessed goals")
    assert field["changed"] is True
    assert field["a_value"] == "DEMO-99-1 — Explain\nDEMO-99-2 — Apply\n"


def _prose(n: int, seed: str = "w") -> str:
    return " ".join(f"{seed}{i}" for i in range(n))


def test_a_long_field_with_one_reworded_word_gets_marks():
    a = _prose(600)
    b = a.replace("w300 ", "CHANGED ", 1)
    d = diff.word_diff(a, b)
    assert d["truncated"] is False
    assert [t["text"].strip() for t in d["old"] if t["op"] == "del"] == ["w300"]
    assert [t["text"].strip() for t in d["new"] if t["op"] == "ins"] == ["CHANGED"]


def test_blank_to_long_is_one_exact_insertion_never_truncated():
    big = _prose(10_000)
    d = diff.word_diff("", big)
    assert d == {"old": [], "new": [{"text": big, "op": "ins"}], "truncated": False}
    d = diff.word_diff(big, "")
    assert d == {"old": [{"text": big, "op": "del"}], "new": [], "truncated": False}


def test_the_bound_is_on_the_shorter_side_and_on_the_product():
    assert diff.word_diff(_prose(50), _prose(20_000, "x"))["truncated"] is False
    n = diff.MAX_DIFF_WORDS + 1
    assert diff.word_diff(_prose(n), _prose(n, "x"))["truncated"] is True
    assert diff.word_diff(_prose(400), _prose(50_000, "x"))["truncated"] is True
    assert 400 * 50_000 > diff.MAX_DIFF_CELLS


def test_the_adversarial_case_finishes():
    import random
    vocab = ["alpha", "beta", "gamma", "delta", "eps", "zeta", "eta", "theta"]
    rnd = random.Random(4000)
    a = " ".join(rnd.choice(vocab) for _ in range(diff.MAX_DIFF_WORDS))
    b = " ".join(rnd.choice(vocab) for _ in range(diff.MAX_DIFF_WORDS))
    t0 = time.perf_counter()
    d = diff.word_diff(a, b)
    assert d["truncated"] is False
    assert time.perf_counter() - t0 < 10


def test_a_pathological_pair_inside_the_size_bound_is_refused_not_hung():
    vocab = ["alpha", "beta", "gamma", "delta", "eps", "zeta", "eta", "theta"]
    a = " ".join(vocab[(i * 7) % 8] for i in range(1500))
    b = " ".join(vocab[(i * 5 + 3) % 8] for i in range(1500))
    t0 = time.perf_counter()
    d = diff.word_diff(a, b)
    assert d["truncated"] is True
    assert d["old"] == [{"text": a, "op": "same"}]
    assert d["new"] == [{"text": b, "op": "same"}]
    assert time.perf_counter() - t0 < 10
