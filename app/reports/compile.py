from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from app import config

TYPST_BIN = config._env("TYPST", "typst")

_DEFAULT_TIMEOUT = 120.0


def _timeout_setting() -> float:
    raw = config._env("TYPST_TIMEOUT", "").strip()
    if not raw:
        return _DEFAULT_TIMEOUT
    try:
        value = float(raw)
    except ValueError:
        value = 0.0
    if not value > 0 or value == float("inf"):
        raise SystemExit(
            f"CURRICULOOM_TYPST_TIMEOUT={raw!r} is not a positive number of "
            "seconds. Refusing to start.")
    return value


def check_settings() -> None:
    _timeout_setting()


COMPILE_TIMEOUT = _timeout_setting()


class CompileError(RuntimeError): ...


def typst_available() -> bool:
    return shutil.which(TYPST_BIN) is not None


def compile_pdf(typ_path: Path, timeout: float = COMPILE_TIMEOUT) -> Path:
    typ_path = Path(typ_path)
    pdf_path = typ_path.with_suffix(".pdf")
    env = {"PATH": os.environ.get("PATH", ""),
           "XDG_CACHE_HOME": os.environ.get("XDG_CACHE_HOME", "/tmp")}
    try:
        proc = subprocess.run(
            [TYPST_BIN, "compile", "--", typ_path.name, pdf_path.name],
            cwd=str(typ_path.parent), capture_output=True, text=True,
            timeout=timeout, env=env)
    except (FileNotFoundError, PermissionError) as e:
        raise CompileError(
            f"typst is not installed or not executable (looked for "
            f"{TYPST_BIN!r}). The .typ source was written and is still "
            "downloadable.") from e
    except subprocess.TimeoutExpired as e:
        raise CompileError(f"typst timed out after {timeout:.0f}s.") from e
    if proc.returncode != 0:
        raise CompileError(
            f"typst failed (exit {proc.returncode}): "
            f"{(proc.stderr or proc.stdout or '').strip()[:2000]}")
    if not pdf_path.exists():
        raise CompileError("typst reported success but wrote no PDF.")
    return pdf_path
