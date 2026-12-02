from __future__ import annotations

from functools import lru_cache

from app.validation.messages_common import (
    _generic_body, _ok_body, _s, _tidy,
)

__all__ = ["boilerplate", "copy_all"]

_FIELDS = ("rule_id", "status", "scope", "scope_name", "message", "evidence")

_PASS_STATUSES = {"pass", "na"}
_ACTION_ORDER = {"fail": 0, "error": 1, "warn": 2, "manual": 3}


def _rule_map() -> dict:
    try:
        from app.validation import selection
        return _rule_map_for(selection.selected_ids())
    except Exception:
        return {}


@lru_cache(maxsize=None)
def _rule_map_for(ids: frozenset) -> dict:
    try:
        from app.validation.engine import discover_rules
        return {m.RULE.get("id"): dict(m.RULE)
                for m in discover_rules(only=ids)}
    except Exception:
        return {}


def _citation(rule_id: str) -> str:
    rule = _rule_map().get(rule_id)
    if not rule:
        return f"(Review check {rule_id})"
    title = rule.get("title") or rule_id
    checklist = _s(rule.get("checklist")).strip()
    if checklist:
        return f"(Review check {rule_id} — {title}, {checklist})"
    return f"(Review check {rule_id} — {title})"


def _as_mapping(finding) -> dict:
    if isinstance(finding, dict):
        return finding
    get = getattr(finding, "get", None)
    if callable(get):
        return finding
    return {key: getattr(finding, key, None) for key in _FIELDS}


def _error_body(rule_id: str) -> str:
    return (f"The automated check {rule_id} could not be run for this review "
            "because of an internal error, so no conclusion can be drawn about "
            "this point. No action is required from you; the reviewer will "
            "check it by hand.")


def _discover_builders() -> dict:
    import importlib
    import pkgutil
    import re
    from app.validation import messages_rules as pkg
    found = {}
    for info in pkgutil.iter_modules(pkg.__path__):
        m = re.fullmatch(r"r(\d+)", info.name)
        if not m:
            continue
        mod = importlib.import_module(f"{pkg.__name__}.{info.name}")
        if hasattr(mod, "build"):
            found[f"R{int(m.group(1)):02d}"] = mod.build
    return found


_BUILDERS = _discover_builders()


def boilerplate(finding) -> str:
    m = _as_mapping(finding)
    rule_id = _s(m.get("rule_id")).strip() or "?"
    scope = _s(m.get("scope")).strip()
    scope_name = _s(m.get("scope_name")).strip()
    status = _s(m.get("status")).strip().lower()
    message = _s(m.get("message"))
    evidence = m.get("evidence")
    evidence = evidence if isinstance(evidence, dict) else {}

    if status in _PASS_STATUSES:
        body = _ok_body(scope, scope_name, status, message)
    elif status == "error":
        body = _error_body(rule_id)
    else:
        builder = _BUILDERS.get(rule_id)
        body = None
        if evidence.get("long_text_state") == "not_fetched":
            builder = None
        if builder is not None:
            try:
                body = builder(scope, scope_name, status, message, evidence)
            except Exception:
                body = None
        if body is None:
            body = _generic_body(scope, scope_name, status, message, evidence)
    return f"{_tidy(body)} {_citation(rule_id)}"


def _group_key(m: dict) -> str:
    scope = _s(m.get("scope")).strip()
    scope_name = _s(m.get("scope_name")).strip()
    evidence = m.get("evidence")
    evidence = evidence if isinstance(evidence, dict) else {}
    if scope.startswith("course:"):
        return scope_name or scope
    if scope.startswith("assessment:"):
        course = evidence.get("course")
        if isinstance(course, str) and course.strip():
            return course.strip()
        return scope_name or scope
    if scope.startswith("goal:"):
        for key in ("referenced_by_courses", "courses", "assessment_courses"):
            value = evidence.get(key)
            if isinstance(value, list) and value:
                names = sorted({_s(v).strip() for v in value if _s(v).strip()})
                if names:
                    return " & ".join(names)
        return "Programme level"
    return scope_name or scope or "Programme level"


def _sort_key(m: dict):
    return (_ACTION_ORDER.get(_s(m.get("status")).strip().lower(), 4),
            _s(m.get("rule_id")),
            _s(m.get("scope")),
            _s(m.get("message")))


def copy_all(findings, dump_label: str = "", coverage: str = "") -> str:
    partial = _s(coverage).strip()
    partial = "" if partial in ("", "complete") else partial
    groups: dict[str, list] = {}
    for finding in (findings or []):
        m = _as_mapping(finding)
        if _s(m.get("status")).strip().lower() in _PASS_STATUSES:
            continue
        groups.setdefault(_group_key(m), []).append(m)

    review = (f"assessment review of {dump_label.strip()}"
              if dump_label.strip() else "assessment review")
    lines = ["Dear colleagues,", "",
             f"Below is an overview of the points that need attention in the "
             f"{review}.", ""]
    if not groups:
        if partial == "none selected":
            lines += ["No checks were selected, so nothing was reviewed; this "
                      "does not mean there are no deficiencies.", ""]
        elif partial:
            lines += ["No deficiencies were flagged among the checks that were "
                      f"run, but the review is not complete ({partial}), so this "
                      "does not mean there are none.", ""]
        else:
            lines += ["The review did not flag any deficiencies: all checks came "
                      "back positive or not applicable.", ""]
    else:
        for name in sorted(groups, key=lambda s: (s.casefold(), s)):
            lines += [name, ""]
            for m in sorted(groups[name], key=_sort_key):
                lines += ["– " + boilerplate(m), ""]
    if groups and partial:
        lines += [f"Note: this overview is partial ({partial}); points outside "
                  "what was covered are not listed.", ""]
    lines.append("If you would like to discuss these findings, we are happy "
                 "to schedule a meeting.")
    return "\n".join(lines)
