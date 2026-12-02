from __future__ import annotations


from app.store import archive
from app.validation.context import ModelContext
from app.years import sort_academic_years
from app.diff.assessments import _diff_assessments
from app.diff.ilo_links import ilo_coupling_diff
from app.diff.lookup import _coded_courses, duplicate_course_codes, find_course
from app.diff.snapshots import _model_of, _moment, _side_labels, _snapshot_meta, sides_reversed
from app.diff.values import _diffable_fields, value_pair


def snapshots_with_course(code: str) -> list[dict]:
    out: list[dict] = []
    for dump in archive.list_dumps():
        if not dump.supported():
            continue
        model = dump.model()
        if not model:
            continue
        if find_course(model, code) is None:
            continue
        when, programme, year = _snapshot_meta(dump, model)
        out.append({"snapshot_id": dump.dump_id, "when": when,
                    "programme": programme, "year": year})
    return out


def default_diff_pair(snaps: list[dict]) -> tuple[str, str]:
    if not snaps:
        return "", ""
    ordered = _newest_first(snaps)
    newer = ordered[0]
    same = [s for s in ordered[1:]
            if (s.get("programme") or "") == (newer.get("programme") or "")]
    older = same[0] if same else newer
    return older["snapshot_id"], newer["snapshot_id"]


def ordered_pair(one: dict, other: dict) -> tuple[str, str]:
    newer, older = _newest_first([one, other])
    return older["snapshot_id"], newer["snapshot_id"]


def _newest_first(snaps: list[dict]) -> list[dict]:
    ranked = {y: i for i, y in enumerate(_sorted_years(snaps))}
    ordered = sorted(snaps, key=lambda s: _moment(str(s.get("when") or "")),
                     reverse=True)
    ordered.sort(key=lambda s: ranked.get(str(s.get("year") or "").strip(),
                                          len(ranked)))
    return ordered


def _sorted_years(snaps: list[dict]) -> list[str]:
    return sort_academic_years(s.get("year") for s in snaps)


def snapshot_pair_diff(snap_a_id: str, snap_b_id: str) -> dict:
    dump_a = archive.get_dump(snap_a_id)
    dump_b = archive.get_dump(snap_b_id)
    if dump_a is None:
        raise ValueError(f"unknown snapshot: {snap_a_id!r}")
    if dump_b is None:
        raise ValueError(f"unknown snapshot: {snap_b_id!r}")

    model_a, model_b = _model_of(dump_a), _model_of(dump_b)
    ctx_a, ctx_b = ModelContext(model_a), ModelContext(model_b)
    when_a, prog_a, year_a = _snapshot_meta(dump_a, model_a)
    when_b, prog_b, year_b = _snapshot_meta(dump_b, model_b)

    ca, cb = _coded_courses(model_a), _coded_courses(model_b)
    rows: list[dict] = []
    for key in sorted(set(ca) | set(cb)):
        code = (cb.get(key) or ca.get(key))[0]
        a_record = ca[key][1] if key in ca else None
        b_record = cb[key][1] if key in cb else None
        if a_record and b_record:
            fa, fb = _diffable_fields(a_record), _diffable_fields(b_record)
            changes = 0
            for field_key in set(fa) | set(fb):
                av, bv = value_pair(ctx_a, a_record if field_key in fa else None,
                                    ctx_b, b_record if field_key in fb else None,
                                    field_key)
                if av != bv:
                    changes += 1
            changes += len(_diff_assessments(ctx_a, a_record, ctx_b, b_record))
            links = ilo_coupling_diff(ctx_a, a_record, ctx_b, b_record)
            changes += links["counts"]["changed"]
            reworded = links["reworded"]
            status = "changed" if changes else "unchanged"
        else:
            status = "added" if b_record else "removed"
            changes = reworded = 0
        record = a_record or b_record
        rows.append({"code": code, "name": (record or {}).get("name") or code,
                     "status": status, "changes": changes,
                     "ilo_reworded": reworded})

    summary = {s: sum(1 for r in rows if r["status"] == s)
               for s in ("changed", "added", "removed", "unchanged")}
    side_a = {"snapshot_id": snap_a_id, "when": when_a, "programme": prog_a,
              "year": year_a, "demo": dump_a.is_demo(),
              "duplicate_codes": duplicate_course_codes(model_a)}
    side_b = {"snapshot_id": snap_b_id, "when": when_b, "programme": prog_b,
              "year": year_b, "demo": dump_b.is_demo(),
              "duplicate_codes": duplicate_course_codes(model_b)}
    side_a["label"], side_b["label"] = _side_labels(side_a, side_b)
    return {
        "a": side_a,
        "b": side_b,
        "sides_reversed": sides_reversed(side_a, side_b),
        "same_programme": (prog_a or "") == (prog_b or ""),
        "courses": rows,
        "summary": summary,
        "ilo_reworded_courses": sum(1 for r in rows if r["ilo_reworded"]),
    }
