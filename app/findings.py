from __future__ import annotations


def finding_key(f: dict) -> str:
    scope = f.get("scope") or ""
    kind = scope.split(":", 1)[0] if ":" in scope else scope
    if kind in ("course", "programme", ""):
        return ""
    name = f.get("scope_name") or (scope.split(":", 1)[1] if ":" in scope else "")
    return f"{kind}:{name}"


def record_link(scope: str, record_kinds: dict) -> tuple[str, str]:
    kind, _, rid = (scope or "").partition(":")
    if rid and rid in record_kinds and kind in (record_kinds[rid], "record"):
        return rid, record_kinds[rid]
    return "", ""
