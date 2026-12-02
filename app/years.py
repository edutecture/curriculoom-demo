from __future__ import annotations

import re

_AY_LABEL = re.compile(r"^\d{4}-\d{4}$")


def sort_academic_years(years) -> list[str]:
    seen = {str(y).strip() for y in years if y and str(y).strip()}
    real = sorted((y for y in seen if _AY_LABEL.match(y)), reverse=True)
    fallback = sorted((y for y in seen if not _AY_LABEL.match(y)), reverse=True)
    return real + fallback
