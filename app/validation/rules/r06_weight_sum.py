from __future__ import annotations

from app.validation.context import ModelContext
from app.validation.engine import Finding

RULE = {
    "id": "R06",
    "title": "Assessment weights sum to 100%",
    "checklist": "",
    "group": "reviewer",
    "order": 110,
    "description": (
        "Per course, every assessment must have a weight (0 for one that "
        "does not count), and the weights should sum to 100 (tolerance "
        "99.5-100.5). A missing weight, a deviating sum and a weight that is "
        "not a number from 0 to 100 are warned, with the per-assessment "
        "breakdown; a course without any assessment is flagged for manual "
        "review, and a course whose assessments all sit in its sub-courses "
        "is not applicable."
    ),
}

WEIGHT = "assessment_weight_percent"
LOW, HIGH = 99.5, 100.5


_RAW_MAX = 80


def _as_typed(value) -> str:
    text = value if isinstance(value, str) else repr(value)
    return text if len(text) <= _RAW_MAX else text[:_RAW_MAX] + "…"


def run(ctx: ModelContext) -> list[Finding]:
    findings: list[Finding] = []
    for course in ctx.courses():
        scope, scope_name = ctx.scope(course)
        weighted: list[dict] = []
        unweighted: list[dict] = []
        invalid: list[dict] = []
        for assessment in ctx.assessments_of(course):
            state, w = ctx.number_state(assessment, WEIGHT)
            name = assessment.get("name") or assessment["id"]
            if state == "number" and 0 <= w <= 100:
                weighted.append({"assessment": assessment["id"], "name": name,
                                 WEIGHT: w})
            elif state == "missing":
                unweighted.append({"assessment": assessment["id"], "name": name,
                                   WEIGHT: None})
            else:
                invalid.append({"assessment": assessment["id"], "name": name,
                                "value": _as_typed(ctx.value(assessment, WEIGHT))})

        evidence = {"weights": weighted, "no_weight": unweighted}
        if invalid:
            evidence["invalid_weights"] = invalid
        if not weighted and not invalid and not unweighted:
            nested = ctx.sub_courses(course)
            if nested:
                evidence["sub_courses"] = [c.get("name") or c["id"] for c in nested]
                findings.append(Finding(
                    RULE["id"], "na", scope, scope_name,
                    "This course has no assessments of its own; its "
                    f"{len(nested)} sub-course(s) are checked as courses.",
                    evidence))
            else:
                findings.append(Finding(
                    RULE["id"], "manual", scope, scope_name,
                    "This course has no assessments, so there are no weights "
                    "to add up — verify the assessment plan exists.",
                    evidence))
            continue
        missing = (" Every assessment needs a weight; enter 0 for one that "
                   "does not count towards the grade.")
        names_missing = ", ".join(e["name"] for e in unweighted)
        if not weighted and not invalid:
            findings.append(Finding(
                RULE["id"], "warn", scope, scope_name,
                f"None of the {len(unweighted)} assessment(s) of this course "
                f"has a weight: {names_missing}.{missing}",
                evidence))
            continue

        total = round(sum(e[WEIGHT] for e in weighted), 2)
        if weighted:
            evidence["sum"] = total
            evidence["sum_ok"] = LOW <= total <= HIGH
        no_weight = (f" {len(unweighted)} assessment(s) have no weight: "
                     f"{names_missing}.{missing}" if unweighted else "")
        if invalid:
            listing = ", ".join(f"{e['name']}={e['value']!r}" for e in invalid)
            rest = (f" The other weights sum to {total:g}%." if weighted else "")
            findings.append(Finding(
                RULE["id"], "warn", scope, scope_name,
                f"{len(invalid)} assessment weight(s) are not a percentage "
                f"from 0 to 100: {listing}.{rest}{no_weight}",
                evidence))
        elif LOW <= total <= HIGH and not unweighted:
            findings.append(Finding(
                RULE["id"], "pass", scope, scope_name,
                f"Assessment weights sum to {total:g}%.",
                evidence))
        elif LOW <= total <= HIGH:
            findings.append(Finding(
                RULE["id"], "warn", scope, scope_name,
                f"{len(unweighted)} assessment(s) have no weight: "
                f"{names_missing}.{missing} The weights that are entered sum "
                f"to {total:g}%.",
                evidence))
        else:
            breakdown = ", ".join(f"{e['name']}={e[WEIGHT]:g}%" for e in weighted)
            findings.append(Finding(
                RULE["id"], "warn", scope, scope_name,
                f"Assessment weights sum to {total:g}% instead of 100% "
                f"({breakdown}).{no_weight}",
                evidence))
    return findings
