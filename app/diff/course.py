from __future__ import annotations

from app.store import archive
from app.validation.context import ModelContext
from app.diff.assessments import _diff_assessments
from app.diff.ilo_links import ilo_coupling_diff
from app.diff.lookup import course_key, duplicate_course_codes, find_course
from app.diff.matrices import course_coupling_diff
from app.diff.snapshots import _model_of, _side_labels, _snapshot_meta, sides_reversed
from app.diff.values import _diffable_fields, _field_name, goal_pair, value_pair
from app.diff.words import _token_pair


def course_diff(code: str, snap_a_id: str, snap_b_id: str) -> dict:
    dump_a = archive.get_dump(snap_a_id)
    dump_b = archive.get_dump(snap_b_id)
    if dump_a is None:
        raise ValueError(f"unknown snapshot: {snap_a_id!r}")
    if dump_b is None:
        raise ValueError(f"unknown snapshot: {snap_b_id!r}")

    model_a, model_b = _model_of(dump_a), _model_of(dump_b)
    ctx_a, ctx_b = ModelContext(model_a), ModelContext(model_b)
    course_a, course_b = find_course(model_a, code), find_course(model_b, code)

    when_a, prog_a, year_a = _snapshot_meta(dump_a, model_a)
    when_b, prog_b, year_b = _snapshot_meta(dump_b, model_b)

    fields_a = _diffable_fields(course_a)
    fields_b = _diffable_fields(course_b)

    fields: list[dict] = []
    for field_key in sorted(set(fields_a) | set(fields_b)):
        in_a, in_b = field_key in fields_a, field_key in fields_b
        av, bv = value_pair(ctx_a, course_a if in_a else None,
                            ctx_b, course_b if in_b else None, field_key)
        name = (_field_name(ctx_a, course_a, field_key) if in_a
                else _field_name(ctx_b, course_b, field_key))
        fields.append({"field_key": field_key, "name": name,
                       "a_value": av, "b_value": bv, "changed": av != bv,
                       **_token_pair(av, bv),
                       **goal_pair(ctx_a, course_a if in_a else None,
                                   ctx_b, course_b if in_b else None,
                                   field_key)})

    differs = {f["field_key"] for f in fields if f["changed"]}
    added_fields = sorted((set(fields_b) - set(fields_a)) & differs)
    removed_fields = sorted((set(fields_a) - set(fields_b)) & differs)

    side_a = {"snapshot_id": snap_a_id, "when": when_a, "programme": prog_a,
              "year": year_a, "demo": dump_a.is_demo(),
              "present": course_a is not None,
              "course_id": course_a["id"] if course_a else None,
              "name": course_a.get("name") if course_a else None}
    side_b = {"snapshot_id": snap_b_id, "when": when_b, "programme": prog_b,
              "year": year_b, "demo": dump_b.is_demo(),
              "present": course_b is not None,
              "course_id": course_b["id"] if course_b else None,
              "name": course_b.get("name") if course_b else None}
    side_a["label"], side_b["label"] = _side_labels(side_a, side_b)
    key = course_key(code)
    for side, model in ((side_a, model_a), (side_b, model_b)):
        side["duplicate_code"] = key in {
            course_key(c) for c in duplicate_course_codes(model)}
    return {
        "code": code,
        "a": side_a,
        "b": side_b,
        "sides_reversed": sides_reversed(side_a, side_b),
        "same_programme": (prog_a or "") == (prog_b or ""),
        "fields": fields,
        "added_fields": added_fields,
        "removed_fields": removed_fields,
        "assessments_diff": _diff_assessments(ctx_a, course_a, ctx_b, course_b),
        "ilo_coupling": ilo_coupling_diff(ctx_a, course_a, ctx_b, course_b),
        "coupling": course_coupling_diff(ctx_a, course_a, ctx_b, course_b),
    }


