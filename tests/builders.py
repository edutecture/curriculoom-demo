from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

_U = object()

from app.demo.catalogue import (  # noqa: E402
    FIELD_DEFS as _CATALOGUE, V_EXAM, V_NONE, V_TALK, V_TASK)  # noqa: F401  (re-exported to tests)

_TEST_REQUIRED = {"name", "course_code", "section_header"}
DEFS = {k: (d, n, t, k in _TEST_REQUIRED, tip)
        for k, (d, n, t, _r, tip) in _CATALOGUE.items()}

EXTRA_KWARGS: dict = {}
if not os.environ.get("CURRICULOOM_BASE_DEFS_ONLY"):
    import importlib.util as _ilu
    for _extra_file in sorted((PROJECT_ROOT / "tests").glob("*/extra_defs.py")):
        _spec = _ilu.spec_from_file_location("_extra_defs", _extra_file)
        _mod = _ilu.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        DEFS.update(_mod.EXTRA_DEFS)
        EXTRA_KWARGS.update(_mod.EXTRA_KWARGS)


class ModelBuilder:
    def __init__(self, programme_id: str = "100", name: str = "Test Programme"):
        self.programme_id = programme_id
        self._entry_ids: dict[str, str] = {}
        self.model: dict = {
            "schema_version": 1,
            "vocabulary": "en/3",
            "dump_id": "synthetic",
            "built_at": "2026-09-14T00:00:00+00:00",
            "programme": {"id": programme_id, "name": name, "curricula": ["90412"]},
            "programme_outline": {},
            "courses": {},
            "assessments": {},
            "periods": {},
            "others": {},
            "field_catalogue": {},
            "field_options": {},
            "goals": {},
            "ilos": {},
            "curricula": {"90412": {"abbreviation": "DS26", "description": "Test"}},
            "unresolved_refs": [],
        }
        for field_key, (did, fname, ftype, required, tooltip) in DEFS.items():
            self.model["field_catalogue"][did] = {
                "id": did, "name": fname,
                "field_key": field_key, "type": ftype, "rules": [],
                "required": required,
                "tooltip": tooltip,
                "common_name": fname, "condition": None,
            }
        self._node(programme_id, name, "programme", None, [])

    def _node(self, nid, name, kind, parent, ancestors, is_repeat=False):
        self.model["programme_outline"][nid] = {
            "id": nid, "name": name, "parent": parent, "kind": kind,
            "archived": False, "visible": True, "is_repeat": is_repeat,
            "copied_from": None, "preceded_by": None,
            "ordering": len(self.model["programme_outline"]),
            "ancestors": list(ancestors), "year": None, "semester": None,
            "block": None,
        }

    def _entry(self, label: str) -> str:
        if label not in self._entry_ids:
            eid = str(950 + len(self._entry_ids))
            self._entry_ids[label] = eid
            self.model["field_options"][eid] = {
                "id": eid, "label": label,
                "in_use": True,
            }
        return self._entry_ids[label]

    def _cell(self, field_key: str, value=None) -> dict:
        did, fname, ftype, _req, _tip = DEFS[field_key]
        return {"field_id": did, "name": fname, "type": ftype, "value": value}

    def _lib(self, field_key: str, labels) -> dict:
        cell = self._cell(field_key)
        if labels is None:
            cell["value"], cell["labels"] = [], []
            return cell
        labels = [labels] if isinstance(labels, str) else list(labels)
        cell["value"] = [self._entry(l) for l in labels]
        cell["labels"] = list(labels)
        return cell

    def _goals_cell(self, field_key: str, goal_ids) -> dict:
        cell = self._cell(field_key)
        cell["value"] = [str(g) for g in goal_ids]
        cell["goal_ids"] = [str(g) for g in goal_ids]
        return cell

    def _record(self, iid, name, section, fields, invisible=()):
        self.model[section][iid] = {
            "id": iid, "name": name, "changed_at": 1782864000,
            "archived": False, "visible": True, "fields": fields,
            "hidden_field_ids": [DEFS[c][0] for c in invisible],
            "curriculum_ref": "90412",
        }

    def set_field(self, record_id, field_key, value=None):
        record_of(self.model, record_id)["fields"][field_key] = self._cell(
            field_key, value=value)
        return self

    def set_lib(self, record_id, field_key, labels):
        record_of(self.model, record_id)["fields"][field_key] = self._lib(
            field_key, labels)
        return self

    def set_goals(self, record_id, field_key, goal_ids):
        record_of(self.model, record_id)["fields"][field_key] = self._goals_cell(
            field_key, goal_ids)
        return self

    def set_long_text(self, record_id, field_key, *, exists, fetched=False,
                     value=None):
        cell = self._cell(field_key, value=value)
        cell["exists"] = bool(exists)
        if exists:
            cell["body_ref"] = f"doc:{record_id}:{cell['field_id']}"
        if fetched:
            cell["text_fetched"] = True
        record_of(self.model, record_id)["fields"][field_key] = cell
        return self

    def _extras(self, fields, extra):
        for kw, val in extra.items():
            if kw not in EXTRA_KWARGS:
                raise TypeError(f"unexpected keyword argument {kw!r}")
            field_key, kind = EXTRA_KWARGS[kw]
            fields[field_key] = (self._lib(field_key, val) if kind == "lib"
                                 else self._cell(field_key, value=val))

    def course(self, cid, name, *, goals=None, course_code=_U, block=_U,
               is_repeat=False, invisible=(), parent=None, **extra):
        fields = {
            "name": self._cell("name", value=name),
            "section_header": self._cell("section_header", value=None),
        }
        if course_code is not _U:
            fields["course_code"] = self._cell("course_code", value=course_code)
        if block is not _U:
            fields["teaching_block"] = self._lib("teaching_block", block)
        if goals is not None:
            fields["course_goals"] = self._goals_cell("course_goals", goals)
        self._extras(fields, extra)
        parent = parent or self.programme_id
        ancestors = [parent] + list(self.model["programme_outline"][parent]["ancestors"])
        self._node(cid, name, "course", parent, ancestors,
                   is_repeat=is_repeat)
        self._record(cid, name, "courses", fields, invisible)
        return cid

    def assessment(self, aid, name, course_id, *, weight=_U, implementation=_U,
                   mandatory=_U, resit=_U, min_grade=_U, a_type=_U,
                   function=_U, goals=None, invisible=(), **extra):
        fields = {"name": self._cell("name", value=name)}
        if weight is not _U:
            fields["assessment_weight_percent"] = self._cell("assessment_weight_percent", value=weight)
        if function is not _U:
            fields["assessment_purpose"] = self._lib("assessment_purpose",
                                                      function)
        if implementation is not _U:
            fields["assessment_implementation"] = self._lib("assessment_implementation",
                                                      implementation)
        if mandatory is not _U:
            fields["mandatory_for_final_grade"] = self._lib(
                "mandatory_for_final_grade", mandatory)
        if resit is not _U:
            fields["resit_opportunity"] = \
                self._lib("resit_opportunity",
                          resit)
        if min_grade is not _U:
            fields["minimum_grade"] = self._lib("minimum_grade", min_grade)
        if a_type is not _U:
            fields["examination_form"] = self._lib("examination_form", a_type)
        if goals is not None:
            fields["goals_covered"] = self._goals_cell("goals_covered", goals)
        self._extras(fields, extra)
        course_node = self.model["programme_outline"][course_id]
        self._node(aid, name, "assessment", course_id,
                   [course_id] + list(course_node["ancestors"]))
        self._record(aid, name, "assessments", fields, invisible)
        return aid

    def goal(self, gid, abbreviation=None, description="", *, ilos=(),
             referenced_by=(), dangling=()):
        self.model["goals"][str(gid)] = {
            "id": str(gid),
            "abbreviation": abbreviation if abbreviation is not None else f"G-{gid}",
            "description": description, "description_main": description,
            "curriculum_ref": "90412",
            "ilo_ids": [str(i) for i in ilos],
            "referenced_by_ids": list(referenced_by),
            "dangling_ref_ids": list(dangling),
        }
        return str(gid)

    def ilo(self, iid, abbreviation, description="", goal_ids=()):
        self.model["ilos"][str(iid)] = {
            "id": str(iid),
            "abbreviation": abbreviation,
            "description": description or abbreviation,
            "curriculum_ref": "90412",
            "goal_ids": [str(g) for g in goal_ids],
        }
        return str(iid)

    def build(self) -> dict:
        for section in ("courses", "assessments"):
            recs = self.model[section]
            self.model[section] = {i: recs[i] for i in sorted(recs, key=int)}
        self.model["counts"] = {
            "outline_rows": len(self.model["programme_outline"]),
            "courses": len(self.model["courses"]),
            "assessments": len(self.model["assessments"]),
            "field_catalogue": len(self.model["field_catalogue"]),
            "ilos": len(self.model["ilos"]),
            "goals": len(self.model["goals"]),
            "unresolved_refs": len(self.model["unresolved_refs"]),
        }
        return self.model


_RECORD_SECTIONS = ("courses", "assessments", "periods", "others")


def record_of(model: dict, record_id: str) -> dict:
    for section in _RECORD_SECTIONS:
        if record_id in (model.get(section) or {}):
            return model[section][record_id]
    prog = model.get("programme") or {}
    if prog.get("id") == record_id and "fields" in prog:
        return prog
    raise KeyError(record_id)


def records_of(model: dict) -> list[dict]:
    out = [*model["courses"].values(), *model["assessments"].values()]
    if "fields" in (model.get("programme") or {}):
        out.append(model["programme"])
    return out + [*(model.get("periods") or {}).values(), *(model.get("others") or {}).values()]


def record_ids_of(model: dict) -> list[str]:
    return [r["id"] for r in records_of(model)]


def add_course(model: dict, record: dict) -> None:
    model["courses"][record["id"]] = dict(record)


def course_ids_of(model: dict) -> list[str]:
    return list(model["courses"])


def assessment_ids_of(model: dict) -> list[str]:
    return list(model["assessments"])


def order_assessments(model: dict, order) -> None:
    recs = model["assessments"]
    model["assessments"] = {i: recs[i] for i in order}


def outline_row_of(model: dict, record_id: str) -> dict:
    return model["programme_outline"][record_id]


def goals_of(model: dict) -> dict:
    return model["goals"]


def ilos_of(model: dict) -> dict:
    return model["ilos"]


def catalogue_of(model: dict) -> dict:
    return model["field_catalogue"]


def options_of(model: dict) -> dict:
    return model["field_options"]


def curricula_of(model: dict) -> dict:
    return model.setdefault("curricula", {})


def values_of(row: dict) -> dict:
    return row


def goal_row(goal_id: str, values: dict, ilo_ids=(), referenced_by_ids=None) -> dict:
    row = {"id": goal_id, **values, "ilo_ids": [str(i) for i in ilo_ids]}
    if referenced_by_ids is not None:
        row["referenced_by_ids"] = list(referenced_by_ids)
    return row


def ilo_row(ilo_id: str, values: dict, **extra) -> dict:
    return {"id": ilo_id, **values, **extra}


def make_cell(field_id: str, name: str, ftype: str, value=None) -> dict:
    return {"field_id": field_id, "name": name, "type": ftype, "value": value}


def field_id_of(cell: dict) -> str:
    return cell["field_id"]


def assemble_model(courses=(), assessments=(), goals=None, ilos=None, curricula=None) -> dict:
    courses, assessments = list(courses), list(assessments)
    outline = {c["id"]: {"id": c["id"], "ancestors": [], "kind": "course"} for c in courses}
    outline.update({a["id"]: {"id": a["id"], "ancestors": [courses[0]["id"]] if courses else [],
                              "kind": "assessment"} for a in assessments})
    return {"courses": {c["id"]: c for c in courses},
            "assessments": {a["id"]: a for a in assessments},
            "goals": goals or {}, "ilos": ilos or {}, "programme_outline": outline,
            "curricula": curricula or {}, "field_catalogue": {}}
