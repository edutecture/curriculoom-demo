from __future__ import annotations

from app.validation.context import ModelContext
from app.validation.engine import Finding

RULE = {
    "id": "R07",
    "title": "Required fields are filled",
    "checklist": "",
    "group": "reviewer",
    "order": 120,
    "description": (
        "Per course and per assessment, every field whose definition is marked "
        "required must have a value. Empty required fields are warned with "
        "their field key, display name and tooltip so the fixer knows "
        "what to enter. A required document whose text is not in the snapshot "
        "is flagged for manual review."
    ),
}


def _describe(ctx: ModelContext, record: dict, field_key: str) -> dict:
    cell = ctx.cell(record, field_key)
    defn = ctx.catalogue_entry(ctx.cell_field_id(cell) or "")
    return {
        "field_key": field_key,
        "name": defn.get("name") or cell.get("name") or field_key,
        "tooltip": defn.get("tooltip") or "",
    }


def _listing(described: list[dict]) -> str:
    return "; ".join(
        f"{d['field_key']} ('{d['name']}'"
        + (f" — {d['tooltip']}" if d["tooltip"] else "")
        + ")"
        for d in described)


def run(ctx: ModelContext) -> list[Finding]:
    findings: list[Finding] = []
    for record in ctx.courses() + ctx.assessments():
        missing = ctx.required_missing(record)
        unverified = ctx.required_unverified(record)
        if not missing and not unverified:
            continue
        scope, scope_name = ctx.scope(record)
        described = [_describe(ctx, record, field_key) for field_key in missing]
        unseen = [_describe(ctx, record, field_key) for field_key in unverified]
        evidence: dict = {}
        if missing:
            evidence["missing"] = described
        if unseen:
            evidence["not_in_snapshot"] = unseen
        if ctx.kind_of(record) == "assessment":
            owner = ctx.course_of(record)
            if owner:
                evidence["course"] = owner.get("name") or owner["id"]
        if missing:
            also = (f". In addition, {len(unseen)} required document(s) exist "
                    "at the source but their text is not in this snapshot, so "
                    f"they could not be checked: {_listing(unseen)}"
                    if unseen else "")
            findings.append(Finding(
                RULE["id"], "warn", scope, scope_name,
                f"{len(described)} required field(s) empty: "
                f"{_listing(described)}{also}",
                evidence))
        else:
            findings.append(Finding(
                RULE["id"], "manual", scope, scope_name,
                f"{len(unseen)} required document(s) exist at the source but "
                "their text is not in this snapshot, so they could not be "
                f"checked: {_listing(unseen)}",
                evidence))

    if not findings and not ctx.courses() and not ctx.assessments():
        findings.append(Finding(
            RULE["id"], "na", "programme",
            ctx.programme().get("name") or "programme",
            "this snapshot holds no courses and no assessments, so there is "
            "nothing to check",
            {"courses_checked": 0, "assessments_checked": 0}))
    elif not findings:
        findings.append(Finding(
            RULE["id"], "pass", "programme",
            ctx.programme().get("name") or "programme",
            "All required fields are filled on every course and assessment.",
            {"courses_checked": len(ctx.courses()),
             "assessments_checked": len(ctx.assessments())}))
    return findings
