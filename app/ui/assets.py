from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path

STATIC_DIR = Path(__file__).resolve().parent / "static"


@lru_cache(maxsize=None)
def _token(name: str) -> str:
    try:
        digest = hashlib.sha256((STATIC_DIR / name).read_bytes())
    except OSError:
        return "missing"
    return digest.hexdigest()[:12]


def asset_url(name: str) -> str:
    return f"/static/{name}?v={_token(name)}"
