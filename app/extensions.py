from __future__ import annotations

from typing import Any, Optional


def legacy_env(name: str) -> Optional[str]:
    return None


def field_links(field_key: str) -> list:
    return []


def rule_renumbering() -> dict:
    return {}


def vocabulary_adapter() -> Optional[Any]:
    return None


def normalise(kind: str, obj: Any) -> Any:
    return obj


def migrate_store(name: str, con: Any) -> None:
    return None


def label_aliases() -> dict:
    return {}


def locale_tokens() -> dict:
    return {}


def display_tones() -> dict:
    return {}


def text_fallbacks(name: str) -> tuple:
    return ()


def field_notes(catalogue: dict) -> dict:
    return {"toggle": "", "tag": "", "notes": {}}
