from __future__ import annotations

import re
from typing import Optional

from app.validation.context import ModelContext
from app.diff.values import goal_pair, resolve_value, value_pair
from app.diff.words import _token_pair


_ASSESSMENT_FIELDS = [
    ("assessment_weight_percent", "weight %"),
    ("examination_form", "examination form"),
    ("assessment_implementation", "implementation"),
    ("assessment_purpose", "purpose"),
    ("mandatory_for_final_grade", "mandatory for final grade"),
    ("resit_opportunity", "re-sit / improvement"),
    ("minimum_grade", "minimum grade"),
    ("goals_covered", "assessed goals"),
]

_SET_LIKE = {"goals_covered"}


def _compared_values(ctx: ModelContext, assessment: dict) -> tuple:
    out = []
    for field_key, _label in _ASSESSMENT_FIELDS:
        text = resolve_value(ctx, assessment, field_key)
        if field_key in _SET_LIKE:
            text = "\n".join(sorted(
                part.strip() for part in re.split(r"[\n,]", text)
                if part.strip()))
        out.append(text)
    return tuple(out)


def _pair_same_named(ctx_a: Optional[ModelContext], members_a: list[dict],
                     ctx_b: Optional[ModelContext], members_b: list[dict]
                     ) -> list[tuple[Optional[dict], Optional[dict]]]:
    left = [(_compared_values(ctx_a, x), x) for x in members_a]
    right = [(_compared_values(ctx_b, y), y) for y in members_b]
    pairs: list[tuple[Optional[tuple], Optional[dict], Optional[tuple], Optional[dict]]] = []

    def take(match) -> None:
        for entry in list(left):
            hit = next((other for other in right if match(entry, other)), None)
            if hit is not None:
                left[:] = [e for e in left if e is not entry]
                right[:] = [o for o in right if o is not hit]
                pairs.append((entry[0], entry[1], hit[0], hit[1]))

    take(lambda one, other: one[0] == other[0])
    take(lambda one, other: str(one[1].get("id")) == str(other[1].get("id")))
    left.sort(key=lambda e: e[0])
    right.sort(key=lambda e: e[0])
    for n in range(max(len(left), len(right))):
        va, x = left[n] if n < len(left) else (None, None)
        vb, y = right[n] if n < len(right) else (None, None)
        pairs.append((va, x, vb, y))
    pairs.sort(key=lambda p: (p[1] is None or p[3] is None,
                              p[2] if p[2] is not None else p[0],
                              p[0] if p[0] is not None else ()))
    return [(x, y) for _va, x, _vb, y in pairs]


def _paired_assessments(ctx_a: Optional[ModelContext], course_a: Optional[dict],
                        ctx_b: Optional[ModelContext], course_b: Optional[dict]
                        ) -> tuple[list[tuple[str, dict]], list[tuple[str, dict]]]:
    def members(ctx, course) -> list[dict]:
        return ctx.assessments_of(course) if ctx is not None and course else []

    def by_name(records: list[dict]) -> dict[str, list[dict]]:
        groups: dict[str, list[dict]] = {}
        for a in records:
            groups.setdefault(a.get("name") or a["id"], []).append(a)
        return groups

    records_a, records_b = members(ctx_a, course_a), members(ctx_b, course_b)
    groups_a, groups_b = by_name(records_a), by_name(records_b)
    used: set[str] = set(groups_a) | set(groups_b)
    label_a: dict[int, str] = {}
    label_b: dict[int, str] = {}
    for name in dict.fromkeys([*groups_a, *groups_b]):
        in_a, in_b = groups_a.get(name, []), groups_b.get(name, [])
        if len(in_a) <= 1 and len(in_b) <= 1:
            pairs = [(in_a[0] if in_a else None, in_b[0] if in_b else None)]
        else:
            pairs = _pair_same_named(ctx_a, in_a, ctx_b, in_b)
        for n, (x, y) in enumerate(pairs, start=1):
            label = name
            if n > 1:
                label = f"{name} ({n})"
                while label in used:
                    n += 1
                    label = f"{name} ({n})"
                used.add(label)
            if x is not None:
                label_a[id(x)] = label
            if y is not None:
                label_b[id(y)] = label
    return ([(label_a[id(a)], a) for a in records_a],
            [(label_b[id(b)], b) for b in records_b])


def _diff_assessments(ctx_a: Optional[ModelContext], course_a: Optional[dict],
                      ctx_b: Optional[ModelContext], course_b: Optional[dict]) -> list[dict]:
    named_a, named_b = _paired_assessments(ctx_a, course_a, ctx_b, course_b)
    a_map, b_map = dict(named_a), dict(named_b)
    names = sorted(set(a_map) | set(b_map), key=str.lower)
    out: list[dict] = []
    for name in names:
        in_a, in_b = name in a_map, name in b_map
        record_a = a_map[name] if in_a else None
        record_b = b_map[name] if in_b else None
        fields = []
        changed_any = False
        for _field_key, label in _ASSESSMENT_FIELDS:
            av, bv = value_pair(ctx_a, record_a, ctx_b, record_b, _field_key,
                                set_like=_field_key in _SET_LIKE)
            changed = in_a and in_b and av != bv
            changed_any = changed_any or changed
            fields.append({"field": label, "a_value": av, "b_value": bv,
                           "changed": changed, **_token_pair(av, bv),
                           **goal_pair(ctx_a, record_a, ctx_b, record_b, _field_key,
                                       set_like=_field_key in _SET_LIKE)})
        if in_a and in_b:
            if not changed_any:
                continue
            status = "changed"
        else:
            status = "added" if in_b else "removed"
        out.append({"name": name, "status": status, "fields": fields})
    return out


