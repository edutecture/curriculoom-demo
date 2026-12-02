from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _run(data: Path, *args: str):
    env = {"PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1",
           "PATH": os.environ.get("PATH", ""),
           "CURRICULOOM_DATA": str(data),
           "CURRICULOOM_OVERRIDES_DB": str(data / "overrides.sqlite"),
           "CURRICULOOM_REPORTS": str(data / "reports")}
    if "CURRICULOOM_ROOT" in os.environ:
        env["CURRICULOOM_ROOT"] = os.environ["CURRICULOOM_ROOT"]
    return subprocess.run([sys.executable, *args], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=120)


@pytest.mark.parametrize("args", [
    ["-m", "app.cli", "--help"],
    ["-c", "import app.extensions"],
    ["-c", "import app.config"],
    ["-c", "import app.validation.context"],
    ["-c", "import app.report"],
    ["-c", "import app.main"],
])
def test_first_import_works(args, tmp_path):
    r = _run(tmp_path / "data", *args)
    assert r.returncode == 0, r.stderr[-800:]
