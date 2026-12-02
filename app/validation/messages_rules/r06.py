from __future__ import annotations

from app.validation.messages_common import (
    _num,
    _each,
    _subject,
    _BY_DATE,
)


def build(scope, scope_name, status, message, evidence):
    subject = _subject(scope, scope_name)
    invalid = [row for row in (evidence.get("invalid_weights") or [])
               if isinstance(row, dict)]
    unweighted = _each(row.get("name")
                       for row in (evidence.get("no_weight") or [])
                       if isinstance(row, dict))
    needs = ("Every assessment needs a weight; 0 for one that does not count "
             "towards the grade.")
    no_weight = (f" No weight is entered for: {unweighted}. {needs}"
                 if unweighted else "")
    if status == "warn" and invalid:
        listing = _each(f"{row.get('name')} ('{row.get('value')}')"
                        for row in invalid)
        return (
            f"For {subject}, {len(invalid)} assessment weight(s) cannot be read "
            f"as a percentage from 0 to 100: {listing}.{no_weight} Please "
            f"correct them so that the weights total 100% {_BY_DATE}.")
    if status == "warn":
        total = _num(evidence.get("sum"))
        breakdown = _each(
            f"{row.get('name')}={_num(row.get('assessment_weight_percent'))}%"
            for row in (evidence.get("weights") or [])
            if isinstance(row, dict)
            and _num(row.get("assessment_weight_percent")))
        if not total:
            if not unweighted:
                return None
            return (
                f"For {subject}, no assessment has a weight: {unweighted}. "
                f"{needs} Please enter the weights so that they total 100% "
                f"{_BY_DATE}.")
        if evidence.get("sum_ok") and unweighted:
            return (
                f"For {subject}, no weight is entered for: {unweighted}. "
                f"{needs} The weights that are entered sum to {total}% "
                f"({breakdown}). Please enter the missing weight(s) "
                f"{_BY_DATE}.")
        return (
            f"For {subject}, the assessment weights sum to {total}% instead of "
            f"100% ({breakdown}).{no_weight} Please adjust the weights so that "
            f"they total 100% {_BY_DATE}.")
    return (
        f"For {subject}, no assessment weights are recorded, so the 100% check "
        "cannot run. Please verify that the assessment plan is complete and "
        f"fill in the weights {_BY_DATE}.")
