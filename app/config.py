from __future__ import annotations

import os
from pathlib import Path


def _env(name: str, default: str = "") -> str:
    value = os.environ.get("CURRICULOOM_" + name)
    if value is not None:
        return value
    from app import extensions
    lookup = getattr(extensions, "legacy_env", None)
    legacy = lookup(name) if lookup is not None else None
    return default if legacy is None else legacy


def _env_path(name: str, default) -> Path:
    return Path(_env(name, "").strip() or default)


def _env_int(name: str, default: int) -> int:
    raw = _env(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        raise SystemExit(
            f"CURRICULOOM_{name}={raw!r} is not a whole number. "
            "Refusing to start.") from None


PROJECT_ROOT = _env_path("ROOT", Path(__file__).resolve().parent.parent)
DATA_DIR = _env_path("DATA", PROJECT_ROOT / "data")

DUMPS_DIR = DATA_DIR / "dumps"
INDEX_DB = DATA_DIR / "index.sqlite"
OVERRIDES_DB = _env_path("OVERRIDES_DB", DATA_DIR / "overrides.sqlite")
AUDIT_LOG = DATA_DIR / "audit.jsonl"
REPORTS_DIR = _env_path("REPORTS", DATA_DIR / "reports")
REPORTS_KEEP = _env_int("REPORTS_KEEP", 20)
API_TOKEN = _env("API_TOKEN", "")

UI_USER = _env("UI_USER", "reviewer")
UI_PASSWORD = _env("UI_PASSWORD", "")

AUTH_MODE = _env("AUTH", "").strip().lower()

SOURCE_MODE = _env("SOURCE", "api").strip().lower() or "api"

DEMO_SEED = _env("DEMO_SEED", "1").strip().lower() not in ("0", "off", "false", "no")

MAX_SNAPSHOTS_PER_HOUR = _env_int("MAX_SNAPSHOTS_PER_HOUR", 30)

MAX_CONCURRENT_EXPORTS = _env_int("MAX_CONCURRENT_EXPORTS", 1)

MAX_BODY_BYTES = _env_int("MAX_BODY_BYTES", 1024 * 1024)

MAX_OVERRIDE_ROWS = _env_int("MAX_OVERRIDE_ROWS", 100000)

MAX_ACK_CHANGES_PER_HOUR = _env_int("MAX_ACK_CHANGES_PER_HOUR", 600)

RULES = _env("RULES", "").strip()

DEFAULT_ALLOWED_HOSTS = ("localhost", "127.0.0.1", "[::1]")


def parse_allowed_hosts(raw: str) -> tuple:
    hosts = tuple(h.strip().lower() for h in raw.split(",") if h.strip())
    return hosts or DEFAULT_ALLOWED_HOSTS


ALLOWED_HOSTS = parse_allowed_hosts(_env("ALLOWED_HOSTS", ""))

DEBUG = _env("DEBUG", "").strip().lower() in ("1", "true", "yes", "on")
