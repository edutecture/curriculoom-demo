from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
LIMIT = 500
TOLERATED = 700
FOLDERS = ("app", "tests", "tools", "scripts")
SUFFIXES = {".py", ".html", ".js", ".css", ".sh"}

EXCEPTIONS = {
    "app/ui/static/app.css": "one stylesheet, served in one request",
}
NOT_COUNTED = {
    "app/ui/static/htmx.min.js",
}


def _sources():
    for folder in FOLDERS:
        base = ROOT / folder
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if path.suffix not in SUFFIXES or not path.is_file() or "__pycache__" in path.parts:
                continue
            rel = path.relative_to(ROOT).as_posix()
            if rel not in NOT_COUNTED:
                yield rel, path


def _lines(path: Path) -> int:
    with path.open("rb") as fh:
        return sum(1 for _ in fh)


def test_no_source_file_is_over_the_limit():
    over = []
    for rel, path in _sources():
        n = _lines(path)
        allowed = TOLERATED if rel in EXCEPTIONS else LIMIT
        if n > allowed:
            over.append(f"{rel}: {n} lines (limit {allowed})")
    assert not over, "split these files:\n" + "\n".join(over)


def test_every_exception_is_still_needed():
    if (ROOT / "BUILD-INFO.txt").is_file():
        pytest.skip("release build: comments removed, the list is checked in the source tree")
    stale = [rel for rel in EXCEPTIONS
             if (ROOT / rel).is_file() and _lines(ROOT / rel) <= LIMIT]
    assert not stale, f"no longer over {LIMIT} lines, drop from EXCEPTIONS: {stale}"


def test_the_walk_sees_the_sources():
    seen = {rel for rel, _ in _sources()}
    assert "app/main.py" in seen and "tests/test_file_sizes.py" in seen
