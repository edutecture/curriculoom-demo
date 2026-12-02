"""Deterministic generator for the fictional demo snapshots.

    python -m app.demo.generate [--out DIR]

Regenerates ``app/demo/snapshots/`` (or DIR). Pure stdlib, no clock and no
randomness: running it twice yields byte-identical files. Everything is
invented: the "Northfield Institute", its programmes, courses, ILOs and goals.
No real person, institution or host appears; the only address is example.org.

The demo is deliberately small: TWO programmes (1000, Master in Applied Demo
Studies; 2000, Bachelor in Demo Sciences), each with TWO academic years
(2025-2026, 2026-2027), ONE capture per year (``final``) and TWO courses
(ADS-101/ADS-102 and BDS-101/BDS-102) with the same codes in both years.
Output: one folder per capture, ``<slug>-<academic-year>-final/`` (slugs ``ads``
and ``bds``), with ``manifest.json`` + ``model.json`` (vocabulary ``VOCABULARY``).
Record, goal, ILO, curriculum and staff ids of the two programmes never overlap.

Two layers make the story:

* ``DECISIONS_2026_2027`` (per programme) are the curriculum changes between
  the years. Programme 1000: ADS-101 moves from a 60/40 to a 50/50 weighting,
  drops the resit of its exam, gets a pass threshold and a new coordinator;
  ADS-102 gets a new coordinator and teaching staff, a rewritten first goal, a
  group proposal and a pass threshold on its exam. Programme 2000: BDS-101
  moves from 70/30 to 60/40, gets a pass threshold on its exam and a resit on
  its quiz series, and new teaching staff; BDS-102 gets a new coordinator, a
  rewritten first goal, an optional group source log and a heavier essay.
  They are applied on top of the base data (the 2025-2026 state) to give the
  2026-2027 capture.
* ``CAPTURES`` (``app/demo/programmes.py``) gives each capture a list of flags
  that seed the findings it trips for
  the five checks the demo is written for (R04, R05, R12, R06, R07), so they show
  fail, warn, manual and pass. Programme 1000, 2025-2026: R04 fail,
  R05/R12/R06/R07 warn, R12 manual; 2026-2027: R04 and R12 fail, R06 warn
  (no weights), R05 and R07 pass. Programme 2000, 2025-2026: R04 fail, R12 warn and manual,
  R06 warn; 2026-2027: R04 and R12 fail, R06 and R07 warn. Every course has at
  least one fail or warn from the per-course rules (R04, R12, R06) in each
  year; the test ``test_every_course_has_a_mistake`` asserts it for all eight
  course-years.

Flag grammar (one string each; <c> is a course code, <g> a 0-based goal index):

  uncoupled:<c>:<g>      course ILO with no programme ILO            (R04 fail)
  dangling:<c>:<g>       course ILO connected to a deleted ILO       (R04 fail)
  dupin:<c>              goal 2 repeats goal 1's description         (R05 warn)
  orphan                 goal referenced by nothing                  (R12 manual)
  unassessed:<c>:<g>     goal no assessment covers                   (R12 warn)
  wrongref:<c>           assessment grades another course's goal     (R12 fail)
  w95:<c>, wmissing:<c>  weight sum 95 / no weights                  (R06 warn)
  wlblank:<c>            workload document blank                     (R07 warn)
  sodates:<c>, sounf:<c> session overview with dates and room / with no
                         text in the snapshot (demo data only, no rule reads it)
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

INSTITUTE = "Northfield Institute"
DEFAULT_OUT = Path(__file__).resolve().parent / "snapshots"
VOCABULARY = "en/3"

from .catalogue import FIELD_DEFS as _DEFS  # noqa: E402
from .catalogue import V_NONE  # noqa: E402
from .programmes import CAPTURES, _W  # noqa: E402


def _pm(*paragraphs: str) -> dict:
    return {"type": "doc",
            "content": [{"type": "paragraph",
                         "content": [{"type": "text", "text": p}]} for p in paragraphs]}


def _epoch(stamp: str) -> int:
    return int(datetime.fromisoformat(stamp).astimezone(timezone.utc).timestamp())


class _Options:
    def __init__(self) -> None:
        self.by_label: dict[str, str] = {}
        self.table: dict[str, dict] = {}

    def id(self, label: str) -> str:
        if label not in self.by_label:
            eid = str(950 + len(self.by_label))
            self.by_label[label] = eid
            self.table[eid] = {"id": eid, "label": label,
                               "in_use": True}
        return self.by_label[label]


def _flag_set(flags: set, kind: str) -> set:
    return {tuple(f.split(":")[1:]) for f in flags if f.split(":")[0] == kind}


def _base_record(ci: int, course: tuple, staff0: int = 0) -> dict:
    _code, name, _sem, block, ec, goals, assessments = course
    s = staff0 + ci
    return {
        "name": name, "ec": ec, "block": block,
        "coord": [f"p{s + 1:03d}"], "lect": [f"p{s + 11:03d}", f"p{s + 21:03d}"],
        "goals": [{"text": desc, "ilos": list(ilos)} for desc, ilos in goals],
        "assess": [{"name": a[0], "weight": a[1], "impl": a[2], "type": a[3],
                    "func": a[4], "min": V_NONE,
                    "mand": "No" if a[4] == "Formative" else "Yes",
                    "resit": "Yes" if a[3] == _W else "No",
                    "lg": list(a[5])} for a in assessments],
    }


def _apply_decision(rec: dict, dec: dict) -> None:
    for key in ("coord", "lect"):
        if key in dec:
            rec[key] = list(dec[key])
    for gi, text in dec.get("goals", {}).items():
        rec["goals"][gi]["text"] = text
    for ai, fields in dec.get("a", {}).items():
        rec["assess"][ai].update(fields)


def _resolve(prog: dict, decisions: dict) -> dict:
    recs = {c[0]: _base_record(i, c, prog["staff0"])
            for i, c in enumerate(prog["courses"])}
    for code, dec in decisions.items():
        _apply_decision(recs[code], dec)
    return recs


def _goal_text(recs: dict, flags: set, code: str, gi: int) -> str:
    if gi == 1 and (code,) in _flag_set(flags, "dupin"):
        return recs[code]["goals"][0]["text"]
    return recs[code]["goals"][gi]["text"]


def build_model(prog: dict, ay: str, capture: str, decisions: dict, flags: set,
                finished_at: str) -> tuple[dict, dict]:
    options = _Options()
    cell_ids = {k: v[0] for k, v in _DEFS.items()}
    stamp = _epoch(finished_at)
    pid = prog["id"]
    cid = prog["cid"][ay]
    yy = ay.split("-")[0][2:]
    abbr = f"{prog['abbr']}{yy}"

    model: dict = {
        "schema_version": 1, "vocabulary": VOCABULARY,
        "dump_id": f"{prog['slug']}-{ay}-{capture}", "built_at": finished_at,
        "programme": {"id": pid, "name": prog["name"], "curricula": [cid]},
        "programme_outline": {}, "courses": {}, "assessments": {}, "periods": {},
        "others": {}, "field_catalogue": {}, "field_options": options.table,
        "goals": {}, "ilos": {},
        "curricula": {cid: {"abbreviation": abbr,
                            "name": f"{prog['name']} {ay}",
                            "description": prog["name"]}},
        "unresolved_refs": [],
    }
    for field_key, (did, fname, ftype, required, tip) in _DEFS.items():
        model["field_catalogue"][did] = {
            "id": did, "name": fname, "field_key": field_key,
            "type": ftype, "rules": [], "required": required,
            "tooltip": tip, "common_name": fname,
            "condition": None}

    def cell(field_key: str, value=None) -> dict:
        _d, fname, ftype, _r, _t = _DEFS[field_key]
        return {"field_id": cell_ids[field_key], "name": fname, "type": ftype,
                "value": value}

    def lib(field_key: str, labels) -> dict:
        c = cell(field_key)
        labels = [labels] if isinstance(labels, str) else list(labels)
        c["value"] = [options.id(l) for l in labels]
        c["labels"] = labels
        return c

    def goals_cell(field_key: str, gids: list) -> dict:
        c = cell(field_key)
        c["value"] = list(gids)
        c["goal_ids"] = list(gids)
        return c

    def long_text(record_id: str, field_key: str, state: str, body: dict | None = None) -> dict:
        c = cell(field_key, value=body if state == "filled" else None)
        c["exists"] = state != "blank"
        if c["exists"]:
            c["body_ref"] = f"doc:{record_id}:{cell_ids[field_key]}"
        if state == "filled":
            c["text_fetched"] = True
        return c

    def node(nid, name, kind, parent, ancestors, year=None, sem=None, block=None):
        model["programme_outline"][nid] = {
            "id": nid, "name": name, "parent": parent,
            "kind": kind, "archived": False, "visible": True, "is_repeat": False,
            "copied_from": None, "preceded_by": None,
            "ordering": len(model["programme_outline"]),
            "ancestors": list(ancestors), "year": year, "semester": sem, "block": block}

    node(pid, prog["name"], "programme", None, [])

    ilo_ids = []
    for i, (code, desc) in enumerate(prog["ilos"]):
        iid = str(prog["ilo_id0"] + i)
        ilo_ids.append(iid)
        model["ilos"][iid] = {"id": iid, "abbreviation": code, "description": desc,
                              "curriculum_ref": cid, "goal_ids": []}

    courses = prog["courses"]
    recs = _resolve(prog, decisions)
    uncoupled = _flag_set(flags, "uncoupled")
    dangling = _flag_set(flags, "dangling")
    unassessed = _flag_set(flags, "unassessed")
    wrongref = _flag_set(flags, "wrongref")

    goal_ids: dict[tuple[str, int], str] = {}
    next_gid = prog["goal_id0"]
    for code, *_rest in courses:
        for gi in range(len(recs[code]["goals"])):
            goal_ids[(code, gi)] = str(next_gid)
            next_gid += 1
    for code, *_rest in courses:
        for gi, g in enumerate(recs[code]["goals"]):
            gid = goal_ids[(code, gi)]
            desc = _goal_text(recs, flags, code, gi)
            linked = [ilo_ids[i] for i in g["ilos"]]
            if (code, str(gi)) in uncoupled:
                linked = []
            if (code, str(gi)) in dangling:
                linked = [prog["dangling_ilo"]]
            model["goals"][gid] = {
                "id": gid,
                "abbreviation": f"{code}-G{gi + 1}", "description": desc,
                "description_main": desc, "curriculum_ref": cid,
                "ilo_ids": linked, "referenced_by_ids": [],
                "dangling_ref_ids": []}
            for i in linked:
                if i in model["ilos"]:
                    model["ilos"][i]["goal_ids"].append(gid)
    if "orphan" in flags:
        gid = str(next_gid)
        desc, ilos = prog["orphan"]
        model["goals"][gid] = {
            "id": gid,
            "abbreviation": f"{prog['abbr']}-LEGACY", "description": desc,
            "description_main": desc, "curriculum_ref": cid,
            "ilo_ids": [ilo_ids[i] for i in ilos], "referenced_by_ids": [],
            "dangling_ref_ids": []}
        for i in ilos:
            model["ilos"][ilo_ids[i]]["goal_ids"].append(gid)

    sem_label = {1: "Semester 1", 2: "Semester 2"}
    next_aid = prog["assess_id0"]
    for ci, (code, _n, sem, _b, _e, _g, assessments) in enumerate(courses):
        rec = recs[code]
        course_id = str(prog["course_id0"] + ci)
        first_aid = next_aid
        next_aid += len(assessments)
        name, block, ec_now = rec["name"], rec["block"], rec["ec"]
        gids = [goal_ids[(code, gi)] for gi in range(len(rec["goals"]))]
        fields = {
            "name": cell("name", name),
            "section_header": cell("section_header", None),
            "course_code": cell("course_code", code),
            "teaching_block": lib("teaching_block", f"Block {block}"),
            "course_credits": cell("course_credits", str(ec_now)),
            "course_goals": goals_cell("course_goals", gids),
            "coordinators": cell("coordinators", list(rec["coord"])),
            "lecturers": cell("lecturers", list(rec["lect"])),
        }
        wl = "blank" if (code,) in _flag_set(flags, "wlblank") else "filled"
        fields["workload_description"] = long_text(course_id, "workload_description", wl, _pm(
            f"Total workload {ec_now * 25} hours.",
            f"Contact hours {ec_now * 8}; self-study and assessment preparation "
            f"{ec_now * 17}."))
        so = "unfetched" if (code,) in _flag_set(flags, "sounf") else "filled"
        topics = [_goal_text(recs, flags, code, gi) for gi in range(len(rec["goals"]))]
        paras = [f"Session 1: orientation to {name.lower()} and how the course works."]
        for k, t in enumerate(topics, start=2):
            paras.append(f"Session {k}: {t[0].lower() + t[1:]}.")
        paras.append("Final session: integration, questions and preparation for the "
                     "assessments. Readings are announced on the learning platform.")
        if (code,) in _flag_set(flags, "sodates"):
            paras.append("The guest lecture takes place on 12 March in Room B1.12; "
                         "the review session is on 14-03-2026.")
        fields["session_overview"] = long_text(course_id, "session_overview", so, _pm(*paras))
        model["courses"][course_id] = {
            "id": course_id, "name": name, "changed_at": stamp, "archived": False,
            "visible": True, "fields": fields, "hidden_field_ids": [],
            "curriculum_ref": cid}
        node(course_id, name, "course", pid, [pid], year="Year 1",
             sem=sem_label[sem], block=f"Block {block}")

        weights = "missing" if (code,) in _flag_set(flags, "wmissing") else \
            "95" if (code,) in _flag_set(flags, "w95") else ""
        for ai, a in enumerate(rec["assess"]):
            aid = str(first_aid + ai)
            weight = a["weight"]
            if weights == "95" and ai == len(rec["assess"]) - 1:
                weight -= 5
            ag = [goal_ids[(code, g)] for g in a["lg"]
                  if (code, str(g)) not in unassessed]
            if ai == 0 and (code,) in wrongref and code in prog["wrong_ref"]:
                ag.append(goal_ids[(prog["wrong_ref"][code], 0)])
            afields = {
                "name": cell("name", a["name"]),
                "assessment_weight_percent": cell(
                    "assessment_weight_percent",
                    None if weights == "missing" else str(weight)),
                "assessment_implementation": lib("assessment_implementation", a["impl"]),
                "examination_form": lib("examination_form", a["type"]),
                "assessment_purpose": lib("assessment_purpose", a["func"]),
                "minimum_grade": lib("minimum_grade", a["min"]),
                "mandatory_for_final_grade": lib("mandatory_for_final_grade", a["mand"]),
                "resit_opportunity": lib("resit_opportunity", a["resit"]),
                "goals_covered": goals_cell("goals_covered", ag),
            }
            model["assessments"][aid] = {
                "id": aid, "name": a["name"], "changed_at": stamp, "archived": False,
                "visible": True, "fields": afields, "hidden_field_ids": [],
                "curriculum_ref": cid}
            node(aid, a["name"], "assessment", course_id, [course_id, pid])

    model["counts"] = {
        "outline_rows": len(model["programme_outline"]),
        "courses": len(model["courses"]), "assessments": len(model["assessments"]),
        "field_catalogue": len(model["field_catalogue"]),
        "ilos": len(model["ilos"]), "goals": len(model["goals"]),
        "unresolved_refs": 0}
    counts = dict(model["counts"],
                  records=len(model["courses"]) + len(model["assessments"]),
                  courses_in_scope=len(courses),
                  courses_overall=len(courses))
    return model, counts


def build_manifest(prog: dict, ay: str, capture: str, started: str, finished: str,
                   counts: dict) -> dict:
    name = f"{prog['slug']}-{ay}-{capture}"
    return {
        "schema_version": 1, "dump_id": name, "programme_id": prog["id"],
        "label": capture, "capture": capture, "academic_year": ay,
        "started_at": started, "finished_at": finished, "captured_at": finished,
        "status": "complete", "vocabulary": VOCABULARY,
        "source_user": {"name": "Demo Examiner", "email": "demo@example.org"},
        "institution": INSTITUTE,
        "programme": {"id": prog["id"], "name": prog["name"]},
        "curricula": [{"curriculum_ref": prog["cid"][ay]}],
        "counts": counts, "requests": [], "errors": [],
        "source": {"kind": "demo"},
        "scope": {"semester": "", "block": ""},
    }


def _dump(obj: dict) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False) + "\n"


MARKER = ".generated-demo"
MARKER_TEXT = "written by app.demo.generate; safe to delete and regenerate\n"


class UnownedTarget(RuntimeError): ...


def _own_names() -> set[str]:
    return {f"{prog['slug']}-{ay}-{capture}" for prog, ay, capture, *_ in CAPTURES}


OWN_FILES = (MARKER, "manifest.json", "model.json")


def _owned(child: Path, names: set[str]) -> bool:
    if not (child.name in names and child.is_dir() and not child.is_symlink()
            and (child / MARKER).is_file() and not (child / MARKER).is_symlink()):
        return False
    return all(e.name in OWN_FILES and e.is_file() and not e.is_symlink()
               for e in child.iterdir())


def _remove_own(child: Path) -> None:
    for name in OWN_FILES:
        (child / name).unlink(missing_ok=True)
    child.rmdir()


def generate(out: Path = DEFAULT_OUT) -> list[str]:
    out = Path(out)
    names_ok = _own_names()
    if out.exists():
        if not out.is_dir():
            raise UnownedTarget(f"{out} is not a directory")
        children = sorted(out.iterdir())
        foreign = [c.name for c in children if not _owned(c, names_ok)]
        if foreign:
            raise UnownedTarget(
                f"refusing to write into {out}: it contains entries this generator "
                f"did not create ({', '.join(foreign[:5])}"
                f"{', ...' if len(foreign) > 5 else ''}). Nothing was deleted. "
                "Use an empty or previously generated directory.")
        for child in children:
            _remove_own(child)
    out.mkdir(parents=True, exist_ok=True)
    names = []
    for prog, ay, capture, started, finished, decisions, flags in CAPTURES:
        model, counts = build_model(prog, ay, capture, decisions, flags, finished)
        man = build_manifest(prog, ay, capture, started, finished, counts)
        d = out / man["dump_id"]
        d.mkdir()
        (d / MARKER).write_text(MARKER_TEXT, encoding="utf-8")
        (d / "manifest.json").write_text(_dump(man), encoding="utf-8")
        (d / "model.json").write_text(_dump(model), encoding="utf-8")
        names.append(man["dump_id"])
    return names


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT,
                    help="target directory (default: app/demo/snapshots)")
    args = ap.parse_args(argv)
    try:
        written = generate(args.out)
    except UnownedTarget as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for name in written:
        print(name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
