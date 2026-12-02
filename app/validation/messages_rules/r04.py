from __future__ import annotations

from app.validation.messages_common import (
    _join,
    _subject,
    _cap,
    _BY_DATE,
)


def build(scope, scope_name, status, message, evidence):
    subject = _subject(scope, scope_name)
    courses = _join(evidence.get("referenced_by_courses"))
    where = f", used in course(s) {courses}," if courses else ""
    dangling = _join(evidence.get("dangling_ilo_codes")
                     or evidence.get("dangling_ilo_ids"))
    if dangling:
        ask = ("Please remove the connection that no longer resolves"
               if evidence.get("resolved_ilo_ids") else
               "Please reconnect the course ILO to a valid programme ILO")
        return (
            f"{_cap(subject)}{where} is connected to programme ILO(s) "
            f"{dangling}, which no longer exist in this dump (dangling "
            f"reference). {ask} {_BY_DATE}.")
    if "goal_code" in evidence or "goal" in evidence or "ilo_ids" in evidence:
        return (
            f"{_cap(subject)}{where} is not connected to any programme "
            "ILO. Please connect the course ILO to one or more programme ILOs "
            f"{_BY_DATE}.")
    if courses:
        return (
            f"{_cap(subject)}{where} is referenced by the course but is not "
            "part of the review data, so its programme ILO connections could "
            "not be checked. Please check that this course ILO still exists "
            f"and is connected to a programme ILO {_BY_DATE}.")
    return None
