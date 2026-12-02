from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.demo import generate
from app.sources.base import SnapshotRequest
from app.sources.demo import TEMPLATES_DIR, DemoSource
from app.sources.ingest import store_snapshot
from app.store import archive
from app.store.archive import Dump
from app.validation import selection
from app.validation.engine import run_validation
from builders import assessment_ids_of, catalogue_of, course_ids_of, goals_of, ilos_of, options_of, outline_row_of, record_ids_of, record_of

DEMO_CHECKS = ("R04", "R05", "R12", "R06", "R07")
MAIN = "1000"
SECOND = "2000"
PROGRAMME_IDS = (MAIN, SECOND)


def _tree_bytes(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes()
            for p in sorted(root.rglob("*")) if p.is_file()}


def _check_statuses(dump_dir: Path) -> dict[str, dict[str, int]]:
    report = run_validation(Dump(dump_dir), only_rules=DEMO_CHECKS)
    return {r["id"]: r["counts"] for r in report["rules"]}


@pytest.fixture(autouse=True)
def _isolated_data(tmp_data): ...


@pytest.fixture(scope="module")
def fresh(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("gen") / "snapshots"
    generate.generate(out)
    return out


def test_generator_is_deterministic(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    generate.generate(a)
    generate.generate(b)
    assert _tree_bytes(a) == _tree_bytes(b) and _tree_bytes(a)


def test_committed_snapshots_equal_fresh_output(fresh):
    assert _tree_bytes(TEMPLATES_DIR) == _tree_bytes(fresh), (
        "app/demo/snapshots is stale: run `python -m app.demo.generate`")


def test_every_snapshot_loads_and_no_rule_errors(fresh):
    folders = sorted(p for p in fresh.iterdir() if p.is_dir())
    assert len(folders) == 4
    for d in folders:
        dump = Dump(d)
        model = dump.model()
        assert model["vocabulary"] == archive.VOCABULARY
        assert dump.manifest()["status"] == "complete"
        report = run_validation(dump, only_rules=None)
        assert report["summary"]["rules_run"] > 0
        bad = [r["id"] for r in report["rules"] if r["status"] == "error"]
        assert not bad, (d.name, bad)
        full = run_validation(dump, only_rules={r["id"] for r in report["rules"]}
                              | set(selection.available_ids()))
        assert not [r["id"] for r in full["rules"] if r["status"] == "error"], d.name


def test_the_demo_checks_cover_every_status(fresh):
    seen: dict[str, set[str]] = {k: set() for k in DEMO_CHECKS}
    for d in fresh.iterdir():
        for rid, counts in _check_statuses(d).items():
            seen[rid] |= {s for s, n in counts.items() if n}
    union = set().union(*seen.values())
    assert {"pass", "warn", "fail", "manual"} <= union
    for rid, statuses in seen.items():
        assert len(statuses) >= 2, (rid, statuses)
    assert "fail" in seen["R04"] and "fail" in seen["R12"]
    assert "manual" in seen["R12"] and {"pass", "warn"} <= seen["R06"]


PER_COURSE = ("R04", "R12", "R06")
YEARS = ("2025-2026", "2026-2027")
NAMES = tuple(f"ads-{y}-final" for y in YEARS)
BDS_NAMES = tuple(f"bds-{y}-final" for y in YEARS)


def _report_view(dump_dir: Path) -> tuple[dict, dict]:
    from app.report import courses_view
    dump = Dump(dump_dir)
    report = run_validation(dump, only_rules=DEMO_CHECKS)
    view = courses_view(dump.model(), report)
    return view, {r["id"]: r["status"] for r in report["rules"]}


def _rules_with(findings: list[dict], rule_ids, statuses) -> set[str]:
    return {f["rule_id"] for f in findings
            if f["rule_id"] in rule_ids and f["status"] in statuses}


def test_every_course_has_a_mistake(fresh):
    for d in sorted(p for p in fresh.iterdir() if p.is_dir()):
        view, _ = _report_view(d)
        assert len(view["courses"]) == 2
        for course in view["courses"]:
            assert _rules_with(course["findings"], PER_COURSE, ("fail", "warn")), (
                d.name, course["code"])


def test_demo_shows_fail_warn_and_pass_across_the_course_years(fresh):
    for names, varying in ((NAMES, ("R05", "R07")), (BDS_NAMES, ("R07",))):
        statuses: set[str] = set()
        rule_status: dict[str, set[str]] = {k: set() for k in DEMO_CHECKS}
        for name in names:
            view, overall = _report_view(fresh / name)
            for c in view["courses"]:
                statuses |= {f["status"] for f in c["findings"]
                             if f["rule_id"] in PER_COURSE}
            for rid, st in overall.items():
                rule_status[rid].add(st)
        assert {"fail", "warn", "pass"} <= statuses, names
        for rid in varying:
            assert {"pass", "warn"} <= rule_status[rid], (names, rid)


def test_each_programme_has_two_years_one_capture_each(fresh):
    mans = [json.loads((d / "manifest.json").read_text())
            for d in sorted(fresh.iterdir())]
    assert [(m["programme_id"], m["academic_year"], m["capture"]) for m in mans] == [
        (p, y, "final") for p in PROGRAMME_IDS for y in YEARS]
    assert {m["programme"]["name"] for m in mans} == {
        "Master in Applied Demo Studies", "Bachelor in Demo Sciences"}
    assert all(not m["scope"]["semester"] and
               m["counts"]["courses_in_scope"] == m["counts"]["courses_overall"] == 2
               for m in mans)
    assert len({m["finished_at"] for m in mans}) == 4


def test_programme_id_ranges_do_not_overlap(fresh):
    seen: dict[str, set[str]] = {}
    for d in sorted(fresh.iterdir()):
        m = Dump(d).model()
        ids = (set(record_ids_of(m)) | set(goals_of(m)) | set(ilos_of(m))
               | set(m["curricula"]) | {m["programme"]["id"]})
        seen.setdefault(m["programme"]["id"], set()).update(ids)
    assert not seen[MAIN] & seen[SECOND]


def test_course_codes_are_stable_across_years(fresh):
    def codes(name):
        m = Dump(fresh / name).model()
        return {record_of(m, c)["fields"]["course_code"]["value"] for c in course_ids_of(m)}
    assert codes(NAMES[0]) == codes(NAMES[1]) == {"ADS-101", "ADS-102"}
    assert codes(BDS_NAMES[0]) == codes(BDS_NAMES[1]) == {"BDS-101", "BDS-102"}


def test_decisions_change_field_values_between_the_years(fresh):
    def by_code(name):
        m = Dump(fresh / name).model()
        out = {}
        for i in (record_of(m, c) for c in course_ids_of(m)):
            f = i["fields"]
            out[f["course_code"]["value"]] = (
                f["coordinators"]["value"], f["lecturers"]["value"],
                [(record_of(m, a)["fields"]["assessment_weight_percent"]["value"],
                  record_of(m, a)["fields"]["resit_opportunity"]["labels"])
                 for a in assessment_ids_of(m) if i["id"] in outline_row_of(m, a)["ancestors"]])
        return out
    for names in (NAMES, BDS_NAMES):
        first, second = by_code(names[0]), by_code(names[1])
        for code in first:
            assert first[code] != second[code], code
    first, second = by_code(NAMES[0]), by_code(NAMES[1])
    assert first["ADS-101"][2] == [("60", ["Yes"]), ("40", ["No"])]
    assert second["ADS-101"][2] == [("50", ["No"]), ("50", ["No"])]
    first, second = by_code(BDS_NAMES[0]), by_code(BDS_NAMES[1])
    assert first["BDS-101"][2] == [("70", ["Yes"]), ("25", ["No"])]
    assert second["BDS-101"][2] == [("60", ["Yes"]), ("40", ["Yes"])]


def test_model_has_required_building_blocks(fresh):
    for d in fresh.iterdir():
        m = Dump(d).model()
        courses = [record_of(m, c) for c in course_ids_of(m)]
        assert len(courses) == 2 and ilos_of(m) and goals_of(m) and options_of(m)
        labels = {e["label"] for e in options_of(m).values()}
        assert {"Yes", "No", "Individual", "Group"} <= labels
        defs = catalogue_of(m).values()
        assert any(x["required"] for x in defs) and any(x["tooltip"] for x in defs)
        docs = [c for i in courses for c in i["fields"].values() if c["type"] == "long-text"]
        assert any(c.get("text_fetched") for c in docs)


def test_data_is_fictional(fresh):
    blob = "".join(p.read_text(encoding="utf-8") for p in fresh.rglob("*.json"))
    assert not [a for a in re.findall(r"[\w.+-]+@[\w.-]+", blob)
                if not a.endswith("@example.org")]
    assert "Northfield" in blob


def test_source_lists_two_programmes_with_two_years_and_one_capture_each():
    progs = {p.programme_id: p for p in DemoSource().list_programmes()}
    assert set(progs) == {"1000", "2000"}
    assert progs["2000"].name == "Bachelor in Demo Sciences"
    for pid in PROGRAMME_IDS:
        assert progs[pid].academic_years == ("2025-2026", "2026-2027")
        assert progs[pid].captures == (("2025-2026", "final"), ("2026-2027", "final"))


def test_source_selects_exact_capture_and_rejects_unknown():
    src = DemoSource()
    snap = src.fetch(SnapshotRequest("1000", "2025-2026", "final"))
    assert snap.manifest["label"] == "final" and snap.manifest["academic_year"] == "2025-2026"
    default = src.fetch(SnapshotRequest("1000", "2025-2026"))
    assert default.manifest["label"] == "final"
    newest = src.fetch(SnapshotRequest("1000"))
    assert newest.manifest["academic_year"] == "2026-2027"
    second = src.fetch(SnapshotRequest("2000", "2025-2026"))
    assert second.manifest["programme"]["id"] == "2000"
    assert second.manifest["label"] == "final"
    for bad in (SnapshotRequest("9"), SnapshotRequest("3000"),
                SnapshotRequest("2000", "2019-2020"),
                SnapshotRequest("1000", "2019-2020"),
                SnapshotRequest("1000", "2026-2027", "initial"),
                SnapshotRequest("1000", "2025-2026", "final", semester="Semester 1"),
                SnapshotRequest("1000", "2025-2026", semester="Semester 1"),
                SnapshotRequest("1000", "2025-2026", block="Block 1")):
        with pytest.raises(ValueError):
            src.fetch(bad)


def test_stored_captures_appear_in_archive_compare_and_course_diff(tmp_data):
    requests = [SnapshotRequest("1000", y, "final") for y in YEARS]
    stored = [store_snapshot(DemoSource().fetch(r)) for r in requests]
    ids = [d.dump_id for d in stored]
    assert len(set(ids)) == len(ids)
    assert {d.dump_id for d in archive.list_dumps()} == set(ids)
    from app.main import app
    client = TestClient(app)
    page = client.get("/dumps")
    assert page.status_code == 200 and all(i in page.text for i in ids)
    y1, y2 = ids
    cmp_ = client.get("/compare", params={"a": y1, "b": y2})
    assert cmp_.status_code == 200 and "ADS-101" in cmp_.text and "ADS-102" in cmp_.text
    diff = client.get("/courses/ADS-101/diff", params={"a": y1, "b": y2})
    assert diff.status_code == 200
    course = client.get("/courses/ADS-101")
    assert course.status_code == 200 and y1 in course.text and y2 in course.text


def test_new_snapshot_form_offers_year_and_capture(tmp_data, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "SOURCE_MODE", "demo")
    from app.main import app
    page = TestClient(app).get("/snapshot/new").text
    assert 'name="academic_year"' in page and 'name="label"' in page
    assert "2025-2026" in page and "2026-2027" in page
    assert "Master in Applied Demo Studies" in page
    assert "Bachelor in Demo Sciences" in page
