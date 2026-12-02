from __future__ import annotations

_BY_DATE = "[by <date>]"


def _s(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return str(value)


def _num(value, fallback: str = "") -> str:
    if isinstance(value, bool):
        return fallback
    if isinstance(value, (int, float)):
        return f"{value:g}"
    if isinstance(value, str) and value.strip():
        return value.strip()
    return fallback


def _f(value) -> float | None:
    text = _num(value)
    if not text:
        return None
    try:
        return float(text.replace(",", "."))
    except ValueError:
        return None


def _join(values, sep: str = ", ") -> str:
    out: list[str] = []
    for value in values or []:
        text = _s(value).strip()
        if text and text not in out:
            out.append(text)
    return sep.join(out)


def _each(values, sep: str = ", ") -> str:
    return sep.join(text for text in (_s(v).strip() for v in values or [])
                    if text)


def _quoted(values) -> str:
    return ", ".join(f"'{_s(v).strip()}'" for v in (values or []) if _s(v).strip())


def _present(value) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    return bool(value)


def _subject(scope: str, scope_name: str) -> str:
    kind = scope.split(":", 1)[0] if scope else "record"
    name = scope_name.strip() or scope.strip() or "this record"
    if kind == "course":
        return f"the course '{name}'"
    if kind == "assessment":
        return f"the assessment '{name}'"
    if kind == "goal":
        return f"the course goal '{name}'"
    if kind == "programme":
        return f"the programme '{name}'" if name else "the programme"
    return f"'{name}'"


def _tidy(text: str) -> str:
    text = " ".join(text.split()).strip()
    if text and text[-1] not in ".!?;:":
        text += "."
    return text


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


def _generic_body(scope: str, scope_name: str, status: str, message: str,
                  evidence: dict) -> str:
    subject = _subject(scope, scope_name)
    detail = _tidy(message) or "the recorded check could not be completed."
    return (f"During the assessment review of {subject}, the following point "
            f"needs attention: {detail} Please review this point and take the "
            f"necessary action {_BY_DATE}.")


def _ok_body(scope: str, scope_name: str, status: str, message: str) -> str:
    subject = _subject(scope, scope_name)
    if status == "na":
        detail = _tidy(message) or "there was nothing to check."
        return (f"During the assessment review of {subject}, this check did "
                f"not apply: {detail} Nothing was judged. No action is "
                "required.")
    detail = _tidy(message) or "no deficiencies were found."
    return (f"During the assessment review of {subject}, the check came back "
            f"positive: {detail} No action is required.")
