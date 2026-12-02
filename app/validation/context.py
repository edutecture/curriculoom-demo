from __future__ import annotations

import math
from typing import Any, Optional

from app.validation import goal_scope
from app.validation.cells import (
    _NO, _PLAIN_NUMBER, _YES, _rows, as_text, id_list, id_order, is_filled,
)


class ModelContext:
    def __init__(self, model: dict):
        self._model = model
        self._courses: dict[str, dict] = model.get("courses") or {}
        self._assessments: dict[str, dict] = model.get("assessments") or {}
        self._periods: dict[str, dict] = model.get("periods") or {}
        self._others: dict[str, dict] = model.get("others") or {}
        self._outline: dict[str, dict] = model.get("programme_outline") or {}
        self._goals: dict[str, dict] = _rows(model.get("goals"))
        self._ilos: dict[str, dict] = _rows(model.get("ilos"))
        self._options: dict[str, dict] = model.get("field_options") or {}
        self._catalogue: dict[str, dict] = model.get("field_catalogue") or {}
        self._programme: dict = model.get("programme") or {}
        self._records: dict[str, dict] = {}
        self._kinds: dict[str, str] = {}
        sections = [("course", self._courses), ("assessment", self._assessments)]
        if "fields" in self._programme and self._programme.get("id") is not None:
            sections.append(("programme", {self._programme["id"]: self._programme}))
        sections += [("", self._periods), ("", self._others)]
        for kind, recs in sections:
            for rid, rec in recs.items():
                if rid not in self._records:
                    self._records[rid] = rec
                    self._kinds[rid] = kind or (rec or {}).get("kind") or ""
        self._referenced_goal_ids: Optional[set] = None

    def record(self, record_id: Any) -> Optional[dict]:
        return self._records.get(record_id)

    def has_record(self, record_id: Any) -> bool:
        return record_id in self._records

    def records(self) -> list[dict]:
        return list(self._records.values())

    def kind_of(self, record: Optional[dict], default: str = "") -> str:
        return self._kinds.get((record or {}).get("id")) or (record or {}).get("kind") or default

    def course_ids(self) -> list[str]:
        return list(self._courses)

    def assessment_ids(self) -> list[str]:
        return list(self._assessments)

    def periods(self) -> list[dict]:
        return list(self._periods.values())

    def outline(self) -> dict[str, dict]:
        return self._outline

    def outline_row(self, record_id: Any) -> dict:
        return self._outline.get(record_id) or {}

    def row_kind(self, row: Optional[dict], default: str = "") -> str:
        return (row or {}).get("kind", default)

    def goals(self) -> dict[str, dict]:
        return self._goals

    def ilos(self) -> dict[str, dict]:
        return self._ilos

    def field_catalogue(self) -> dict[str, dict]:
        return self._catalogue

    def catalogue_entry(self, field_id: Any) -> dict:
        return self._catalogue.get(field_id) or {}

    def field_options(self) -> dict[str, dict]:
        return self._options

    def field_option(self, option_id: Any) -> dict:
        return self._options.get(option_id) or {}

    def programme(self) -> dict:
        return self._programme

    def programme_name(self) -> str:
        return self._programme.get("name") or ""

    def curricula(self) -> dict:
        return self._model.get("curricula") or {}

    def unresolved_refs(self) -> list:
        return self._model.get("unresolved_refs") or []

    def counts(self) -> dict:
        return self._model.get("counts") or {}

    def row_values(self, row: Optional[dict]) -> dict:
        return row or {}

    def cell_field_id(self, cell: dict) -> Any:
        return (cell or {}).get("field_id")

    def text_fetched(self, cell: dict) -> bool:
        return bool((cell or {}).get("text_fetched"))

    def hidden_field_ids(self, record: dict) -> list:
        return (record or {}).get("hidden_field_ids") or []

    def referenced_by_ids(self, goal: dict) -> list:
        return (goal or {}).get("referenced_by_ids") or []

    def dangling_ref_ids(self, goal: dict) -> list:
        return (goal or {}).get("dangling_ref_ids") or []

    def courses(self) -> list[dict]:
        return list(self._courses.values())

    def assessments(self) -> list[dict]:
        return list(self._assessments.values())

    def course_groups(self) -> list[tuple[dict, list[dict]]]:
        groups: dict[str, list[dict]] = {}
        for c in sorted(self.courses(), key=lambda c: id_order(c["id"])):
            groups.setdefault(c.get("name") or c["id"], []).append(c)
        out: list[tuple[dict, list[dict]]] = []
        for members in groups.values():
            nodes = [self._outline.get(c["id"], {}) for c in members]
            is_twin_group = len(members) > 1 and any(
                n.get("is_repeat") or n.get("copied_from") or n.get("preceded_by")
                for n in nodes)
            if not is_twin_group:
                out.extend((c, [c]) for c in members)
                continue
            winner = members[0]
            for c in members[1:]:
                if (self._outline.get(winner["id"], {}).get("is_repeat")
                        and not self._outline.get(c["id"], {}).get("is_repeat")):
                    winner = c
            out.append((winner, members))
        return out

    def group_winners(self) -> list[dict]:
        return [winner for winner, _members in self.course_groups()]

    def group_goal_ids(self, members: list[dict]) -> list[str]:
        out: list[str] = []
        for course in members:
            for gid in self.course_goal_ids(course):
                if gid not in out:
                    out.append(gid)
        return out

    def sub_courses(self, course: dict) -> list[dict]:
        cid = course["id"]
        return [c for c in self.courses()
                if c["id"] != cid
                and cid in ((self._outline.get(c["id"]) or {}).get("ancestors") or [])]

    def assessments_of(self, course: dict) -> list[dict]:
        cid = course["id"]
        out = []
        for record in self._assessments.values():
            if not record:
                continue
            owner = self.course_of(record)
            if owner and owner["id"] == cid:
                out.append(record)
        return out

    def course_of(self, assessment: dict) -> Optional[dict]:
        node = self._outline.get(assessment["id"]) or {}
        for anc in node.get("ancestors") or []:
            if self._outline.get(anc, {}).get("kind") == "course" and anc in self._courses:
                return self._courses[anc]
        return None

    def scope(self, record: dict) -> tuple[str, str]:
        return f"{self.kind_of(record) or 'record'}:{record['id']}", record.get("name") or record["id"]

    def cell(self, record: dict, field_key: str) -> dict:
        return (record.get("fields") or {}).get(field_key) or {}

    def value(self, record: dict, field_key: str) -> Any:
        return self.cell(record, field_key).get("value")

    def filled(self, record: dict, field_key: str) -> bool:
        return is_filled(self.value(record, field_key))

    def labels(self, record: dict, field_key: str) -> list[str]:
        return [l for l in self.cell(record, field_key).get("labels", []) if l]

    def has_label(self, record: dict, field_key: str, *wanted: str,
                  substring: bool = False) -> bool:
        have = [l.lower() for l in self.labels(record, field_key)]
        for w in wanted:
            w = w.lower()
            if any((w in l) if substring else (w == l) for l in have):
                return True
        return False

    def is_yes(self, record: dict, field_key: str) -> Optional[bool]:
        labels = [l.lower() for l in self.labels(record, field_key)]
        if not labels:
            return None
        yes = any(l in _YES for l in labels)
        no = any(l in _NO for l in labels)
        if yes and no:
            return None
        if yes:
            return True
        if no:
            return False
        return None

    def number_state(self, record: dict, field_key: str) -> tuple[str, Optional[float]]:
        v = self.value(record, field_key)
        if v is None:
            return "missing", None
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            try:
                x = float(v)
            except OverflowError:
                return "invalid", None
            return ("number", x) if math.isfinite(x) else ("invalid", None)
        if not isinstance(v, str):
            return "invalid", None
        s = "".join(v.split())
        if not s:
            return "missing", None
        s = s.replace(",", ".")
        if s.endswith("%"):
            s = s[:-1]
        if not _PLAIN_NUMBER.fullmatch(s):
            return "invalid", None
        x = float(s)
        return ("number", x) if math.isfinite(x) else ("invalid", None)

    def number(self, record: dict, field_key: str) -> Optional[float]:
        return self.number_state(record, field_key)[1]

    def text(self, record: dict, field_key: str) -> str:
        return as_text(self.value(record, field_key))

    def long_text_state(self, record: dict, field_key: str) -> str:
        cell = self.cell(record, field_key)
        value = cell.get("value")
        filled = (bool(as_text(value)) if isinstance(value, (dict, list, str))
                  else is_filled(value))
        if filled:
            return "filled"
        if cell.get("exists") is True and not cell.get("text_fetched"):
            return "not_fetched"
        return "empty"

    def goal_ids_of(self, record: dict, field_key: Optional[str] = None) -> list[str]:
        out: list[str] = []
        for name, cell in (record.get("fields") or {}).items():
            if field_key and name != field_key:
                continue
            if isinstance(cell, dict) and cell.get("type") == "goal-link":
                ids = id_list(cell.get("goal_ids"))
                if not ids:
                    value = cell.get("value")
                    ids = id_list([v for v in value if isinstance(v, (str, int))]
                                  if isinstance(value, list) else None)
                out.extend(ids)
        seen: set[str] = set()
        return [g for g in out if not (g in seen or seen.add(g))]

    def course_goal_ids(self, course: dict) -> list[str]:
        return self.goal_ids_of(course)

    def assessed_goal_ids(self, assessment: dict) -> list[str]:
        return self.goal_ids_of(assessment)

    def goal_label(self, goal_id: str) -> str:
        g = self._goals.get(goal_id)
        if not g:
            return f"goal {goal_id} (not in this snapshot)"
        code = str(g.get("abbreviation") or goal_id)
        desc = str(g.get("description_main") or g.get("description") or "").strip()[:80]
        return f"{code} — {desc}" if desc else code

    def referenced_goal_ids(self) -> set:
        return goal_scope.referenced_goal_ids(self)

    def unreferenced_goal_ids(self) -> list:
        return goal_scope.unreferenced_goal_ids(self)

    def curriculum_name(self, curriculum_ref: Any) -> str:
        return goal_scope.curriculum_name(self, curriculum_ref)

    def goal_curriculum_ref(self, gid: str) -> str:
        return goal_scope.goal_curriculum_ref(self, gid)

    def own_curriculum_ids(self) -> set:
        return goal_scope.own_curriculum_ids(self)

    def goal_scope_evidence(self) -> dict:
        return goal_scope.goal_scope_evidence(self)

    def tooltip(self, record: dict, field_key: str) -> str:
        did = self.cell(record, field_key).get("field_id")
        return (self._catalogue.get(did or "") or {}).get("tooltip", "")

    def _required_cells(self, record: dict):
        invisible = set(record.get("hidden_field_ids") or [])
        for field_key, cell in (record.get("fields") or {}).items():
            if not isinstance(cell, dict):
                continue
            defn = self._catalogue.get(cell.get("field_id") or "") or {}
            if not defn.get("required") or defn.get("type") == "section":
                continue
            if cell.get("field_id") in invisible:
                continue
            yield field_key, cell, defn

    def required_missing(self, record: dict) -> list[str]:
        out = []
        for field_key, cell, defn in self._required_cells(record):
            if "long-text" in (defn.get("type"), cell.get("type")):
                if self.long_text_state(record, field_key) == "empty":
                    out.append(field_key)
            elif "goal-link" in (defn.get("type"), cell.get("type")):
                if (not self.goal_ids_of(record, field_key)
                        and not is_filled(cell.get("value"))):
                    out.append(field_key)
            elif not is_filled(cell.get("value")):
                out.append(field_key)
        return out

    def required_unverified(self, record: dict) -> list[str]:
        return [field_key for field_key, cell, defn in self._required_cells(record)
                if "long-text" in (defn.get("type"), cell.get("type"))
                and self.long_text_state(record, field_key) == "not_fetched"]
