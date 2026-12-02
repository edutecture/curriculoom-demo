from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from app import cli

ENTRYPOINT = Path(__file__).resolve().parent.parent / "docker" / "entrypoint.sh"

TOP_LEVEL = ["validate", "index", "list", "verify", "export", "export-all",
             "source", "snapshot"]
WRITES_DATA = [("validate", "x"), ("index",), ("snapshot", "--programme", "x")]
READ_ONLY = [("list",), ("verify", "--all"), ("export", "x"), ("export-all",),
             ("source",)]


def _run(tmp_path: Path, *args: str) -> list[str]:
    stub = tmp_path / "python3"
    stub.write_text('#!/bin/sh\nfor a in "$@"; do echo "$a"; done\n')
    stub.chmod(0o755)
    data = tmp_path / "data"
    data.mkdir(exist_ok=True)
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}",
           "CURRICULOOM_DATA": str(data)}
    out = subprocess.run(["/bin/sh", str(ENTRYPOINT), *args], env=env,
                         capture_output=True, text=True, check=True).stdout
    return out.split()


def _is_real_subcommand(*words: str) -> bool:
    try:
        cli.main([*words, "--help"])
    except SystemExit as e:
        return e.code == 0
    return False


@pytest.mark.parametrize("word", TOP_LEVEL)
def test_top_level_subcommands_are_routed_to_the_cli(tmp_path, word):
    assert _run(tmp_path, word, "x") == ["-m", "app.cli", word, "x"]
    assert _is_real_subcommand(word)


def test_anything_else_is_exec_verbatim(tmp_path):
    assert _run(tmp_path, "python3", "-c", "1") == ["-c", "1"]


def test_the_server_is_started_through_app_serve(tmp_path):
    assert _run(tmp_path, "uvicorn", "app.main:app", "--port", "8000") == [
        "-m", "app.serve", "app.main:app", "--port", "8000"]


def _run_with_data(tmp_path: Path, data: Path, *args: str):
    for name in ("python3", "uvicorn"):
        stub = tmp_path / name
        stub.write_text('#!/bin/sh\necho STARTED "$@"\n')
        stub.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}",
           "CURRICULOOM_DATA": str(data)}
    return subprocess.run(["/bin/sh", str(ENTRYPOINT), *args], env=env,
                          capture_output=True, text=True)


needs_non_root = pytest.mark.skipif(
    os.geteuid() == 0, reason="root can write anywhere, so no directory is unwritable")


@needs_non_root
@pytest.mark.parametrize("args", [*WRITES_DATA, ("uvicorn", "app.main:app")])
def test_unwritable_data_dir_is_refused_with_a_chown_hint(tmp_path, args):
    data = tmp_path / "data"
    data.mkdir()
    data.chmod(0o555)
    try:
        r = _run_with_data(tmp_path, data, *args)
    finally:
        data.chmod(0o755)
    assert r.returncode != 0
    assert "STARTED" not in r.stdout, "the app must not start on an unwritable data dir"
    assert "chown 1000:1000 data" in r.stderr
    assert str(data) in r.stderr


@needs_non_root
@pytest.mark.parametrize("args", READ_ONLY)
def test_read_only_subcommands_work_on_an_unwritable_data_dir(tmp_path, args):
    data = tmp_path / "data"
    data.mkdir()
    data.chmod(0o555)
    try:
        r = _run_with_data(tmp_path, data, *args)
    finally:
        data.chmod(0o755)
    assert r.returncode == 0, r.stderr
    assert "STARTED" in r.stdout
    assert "chown" not in r.stderr


@pytest.mark.parametrize("args", [*WRITES_DATA, *READ_ONLY, ("uvicorn", "app.main:app")])
def test_writable_data_dir_starts_normally(tmp_path, args):
    data = tmp_path / "data"
    data.mkdir()
    r = _run_with_data(tmp_path, data, *args)
    assert r.returncode == 0, r.stderr
    assert "STARTED" in r.stdout


def test_missing_data_dir_is_not_an_error(tmp_path):
    r = _run_with_data(tmp_path, tmp_path / "absent", "list")
    assert r.returncode == 0, r.stderr


@needs_non_root
def test_other_commands_skip_the_data_check(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    data.chmod(0o555)
    try:
        r = _run_with_data(tmp_path, data, "python3", "-c", "1")
    finally:
        data.chmod(0o755)
    assert r.returncode == 0, r.stderr
