from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
RUNTIME_LOCK = REPO_ROOT / "requirements.txt"
DEV_LOCK = REPO_ROOT / "requirements-dev.txt"

_PIN_RE = re.compile(r"^([A-Za-z0-9_.\-]+)(?:\[[^\]]*\])?==(\S+)", re.MULTILINE)


def _locked_versions(path: Path) -> dict[str, str]:
    text = path.read_text()
    return {
        name.lower().replace("_", "-"): version
        for name, version in _PIN_RE.findall(text)
    }


def test_lockfiles_exist_and_are_hashed():
    for path in (RUNTIME_LOCK, DEV_LOCK):
        assert path.exists(), f"{path.name} is missing"
        unhashed = _pins_without_hashes(path)
        assert not unhashed, (
            f"{path.name}: these pinned requirements carry no --hash= "
            f"{unhashed}. pip install --require-hashes (docker/Dockerfile for "
            "requirements.txt, .github/workflows/ci.yml for requirements-dev.txt) "
            "rejects the entire install when even one is missing. Recompile "
            "with --generate-hashes.")


def _pins_without_hashes(path: Path) -> list[str]:
    names: list[str] = []
    current: str | None = None
    seen_hash = False
    for raw in path.read_text().splitlines() + ["name-sentinel==0"]:
        line = raw.strip()
        match = _PIN_RE.match(line)
        if match:
            if current is not None and not seen_hash:
                names.append(current)
            current = match.group(1)
            seen_hash = "--hash=sha256:" in line
        elif current is not None and "--hash=sha256:" in line:
            seen_hash = True
    return names


def test_dev_lockfile_is_a_superset_of_runtime():
    runtime = _locked_versions(RUNTIME_LOCK)
    dev = _locked_versions(DEV_LOCK)
    missing = sorted(set(runtime) - set(dev))
    assert not missing, (
        "requirements-dev.txt must contain every package requirements.txt "
        f"does (it -r requirements.in's the runtime file); missing: {missing}. "
        "Recompile requirements-dev.txt from requirements-dev.in."
    )


def test_shared_packages_agree_on_version_across_lockfiles():
    runtime = _locked_versions(RUNTIME_LOCK)
    dev = _locked_versions(DEV_LOCK)
    mismatched = {
        name: (runtime[name], dev[name])
        for name in runtime
        if name in dev and runtime[name] != dev[name]
    }
    assert not mismatched, (
        "requirements.txt and requirements-dev.txt disagree on the version of "
        f"a shared package: {mismatched}. Usually a constraint that only one "
        "compile sees (a dev-only package's upper bound) narrows it. Pin the "
        "listed package(s) explicitly, at the SAME version, in requirements.in "
        "(or requirements-dev.in if the package is dev-only), then recompile "
        "both lockfiles, runtime FIRST (requirements-dev.in takes "
        "requirements.txt as a `-c` constraint, so it must see the new one): "
        "`uv pip compile requirements.in --generate-hashes --python-version 3.12 -o requirements.txt` "
        "then "
        "`uv pip compile requirements-dev.in --generate-hashes --python-version 3.12 -o requirements-dev.txt`."
    )
