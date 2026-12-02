from __future__ import annotations

from app.validation.messages_common import (
    _each,
    _present,
    _subject,
    _cap,
    _BY_DATE,
)


def _names(rows) -> str:
    return _each(
        f"'{d.get('name') or d.get('field_key')}'"
        + (f" ({d.get('tooltip')})" if _present(d.get("tooltip")) else "")
        for d in rows)


def build(scope, scope_name, status, message, evidence):
    subject = _subject(scope, scope_name)
    missing = [d for d in (evidence.get("missing") or [])
               if isinstance(d, dict)]
    unseen = [d for d in (evidence.get("not_in_snapshot") or [])
              if isinstance(d, dict)]
    if missing:
        also = (f" In addition, {len(unseen)} required document(s) could not "
                "be checked because their text is not part of the review "
                f"data: {_names(unseen)}; please confirm that they are filled "
                "in." if unseen else "")
        return (
            f"{_cap(subject)} has {len(missing)} required field(s) still "
            f"empty: {_names(missing)}. Please fill in these fields "
            f"{_BY_DATE}.{also}")
    if unseen:
        return (
            f"For {subject}, {len(unseen)} required document(s) could not be "
            f"checked because their text is not part of the review data: "
            f"{_names(unseen)}. Please confirm that they are filled in "
            f"{_BY_DATE}.")
    return None
