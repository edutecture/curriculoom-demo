from __future__ import annotations

import difflib
import re


_TOKEN_RE = re.compile(r"\s*\S+\s*|\s+")

MAX_DIFF_WORDS = 4_000
MAX_DIFF_CELLS = 16_000_000
MAX_DIFF_WORK = 16_000_000


class _WorkBudgetExceeded(Exception): ...


class _MeteredMatcher(difflib.SequenceMatcher):
    def __init__(self, a, b, budget: int):
        self._budget = budget
        self._spent = 0
        super().__init__(None, a, b, autojunk=False)

    def find_longest_match(self, alo=0, ahi=None, blo=0, bhi=None):
        a, b2j = self.a, self.b2j
        hi = len(a) if ahi is None else ahi
        self._spent += sum(len(b2j.get(a[i], ())) for i in range(alo, hi))
        if self._spent > self._budget:
            raise _WorkBudgetExceeded
        return super().find_longest_match(alo, ahi, blo, bhi)


def word_tokens(text: str) -> list[str]:
    return _TOKEN_RE.findall(text or "")


def word_diff(a: str, b: str, max_words: int = MAX_DIFF_WORDS) -> dict:
    ta, tb = word_tokens(a), word_tokens(b)
    if not ta or not tb:
        return {
            "old": [{"text": a, "op": "del"}] if ta else [],
            "new": [{"text": b, "op": "ins"}] if tb else [],
            "truncated": False,
        }
    unmarked = {
        "old": [{"text": a, "op": "same"}] if a else [],
        "new": [{"text": b, "op": "same"}] if b else [],
        "truncated": True,
    }
    if (min(len(ta), len(tb)) > max_words
            or len(ta) * len(tb) > MAX_DIFF_CELLS):
        return unmarked
    matcher = _MeteredMatcher([t.strip() for t in ta], [t.strip() for t in tb],
                              MAX_DIFF_WORK)
    try:
        opcodes = matcher.get_opcodes()
    except _WorkBudgetExceeded:
        return unmarked
    old: list[dict] = []
    new: list[dict] = []
    for op, i1, i2, j1, j2 in opcodes:
        if op == "equal":
            old.append({"text": "".join(ta[i1:i2]), "op": "same"})
            new.append({"text": "".join(tb[j1:j2]), "op": "same"})
            continue
        if i2 > i1:
            old.append({"text": "".join(ta[i1:i2]), "op": "del"})
        if j2 > j1:
            new.append({"text": "".join(tb[j1:j2]), "op": "ins"})
    return {"old": old, "new": new, "truncated": False}


def _token_pair(av: str, bv: str) -> dict:
    if av == bv:
        return {"a_tokens": [{"text": av, "op": "same"}] if av else [],
                "b_tokens": [{"text": bv, "op": "same"}] if bv else [],
                "diff_truncated": False, "whitespace_only": False}
    wd = word_diff(av, bv)
    return {"a_tokens": wd["old"], "b_tokens": wd["new"],
            "diff_truncated": wd["truncated"],
            "whitespace_only": av.split() == bv.split()}

