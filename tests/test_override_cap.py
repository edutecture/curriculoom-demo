from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config
from app.store import overrides
from conftest import flagged_model_dict, write_dump
from test_exclusions import _manifest
from app.validation.engine import run_validation


def _count(db: Path) -> int:
    con = sqlite3.connect(db)
    try:
        return con.execute("SELECT COUNT(*) FROM overrides").fetchone()[0]
    finally:
        con.close()


def test_default_is_generous():
    assert config.MAX_OVERRIDE_ROWS == 100000


def test_env_override():
    root = Path(__file__).resolve().parents[1]
    out = subprocess.run(
        [sys.executable, "-I", "-B", "-c",
         "import sys; sys.path.insert(0, sys.argv[1]);"
         "from app import config; print(config.MAX_OVERRIDE_ROWS)", str(root)],
        env={**os.environ, "CURRICULOOM_MAX_OVERRIDE_ROWS": "7"},
        capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "7"


def test_new_key_over_cap_is_refused(tmp_data, monkeypatch):
    monkeypatch.setattr(config, "MAX_OVERRIDE_ROWS", 2)
    overrides.set_override("2026-2027", "C-1", "R06", "")
    overrides.set_override("2026-2027", "C-2", "R06", "")
    with pytest.raises(overrides.OverrideCapacityError) as e:
        overrides.set_override("2026-2027", "C-3", "R06", "")
    assert "2" in str(e.value)
    assert _count(config.OVERRIDES_DB) == 2
    assert overrides.get_override("2026-2027", "C-3", "R06", "") is None


def test_existing_key_can_always_be_updated(tmp_data, monkeypatch):
    monkeypatch.setattr(config, "MAX_OVERRIDE_ROWS", 2)
    overrides.set_override("2026-2027", "C-1", "R06", "")
    overrides.set_override("2026-2027", "C-2", "R06", "")
    overrides.set_override("2026-2027", "C-1", "R06", "", active=False)
    assert overrides.is_excluded("2026-2027", "C-1", "R06", "") is False
    overrides.set_override("2026-2027", "C-2", "R06", "", active=True, note="x")
    assert overrides.get_override("2026-2027", "C-2", "R06", "")["note"] == "x"
    assert _count(config.OVERRIDES_DB) == 2


def test_cap_never_deletes_existing_rows(tmp_data, monkeypatch):
    for i in range(4):
        overrides.set_override("2026-2027", f"C-{i}", "R06", "")
    monkeypatch.setattr(config, "MAX_OVERRIDE_ROWS", 1)
    with pytest.raises(overrides.OverrideCapacityError):
        overrides.set_override("2026-2027", "C-new", "R06", "")
    assert _count(config.OVERRIDES_DB) == 4
    overrides.set_override("2026-2027", "C-0", "R06", "", active=False)


def test_zero_means_no_cap(tmp_data, monkeypatch):
    monkeypatch.setattr(config, "MAX_OVERRIDE_ROWS", 0)
    for i in range(5):
        overrides.set_override("2026-2027", f"C-{i}", "R06", "")
    assert _count(config.OVERRIDES_DB) == 5


DUMP_ID = "20261001T000000Z__programme-100__d"


@pytest.fixture
def client(tmp_data):
    from app.main import app
    dump = write_dump(DUMP_ID, model=flagged_model_dict(),
                      manifest=_manifest("2026-2027"))
    dump.write_validation(run_validation(dump))
    return TestClient(app)


def _post(client, course, active="1"):
    return client.post(f"/dumps/{DUMP_ID}/overrides",
                       data={"rule_id": "R06", "course_code": course,
                             "finding_key": "", "active": active},
                       follow_redirects=False)


def test_endpoint_refuses_new_row_over_cap_with_a_clear_4xx(client, monkeypatch):
    monkeypatch.setattr(config, "MAX_OVERRIDE_ROWS", 1)
    assert _post(client, "DEMO-01").status_code == 303
    r = _post(client, "DEMO-02")
    assert 400 <= r.status_code < 500
    assert "full" in r.text.lower() and "1" in r.text
    assert overrides.get_override("2026-2027", "DEMO-02", "R06", "") is None


def test_endpoint_still_toggles_existing_row_at_cap(client, monkeypatch):
    monkeypatch.setattr(config, "MAX_OVERRIDE_ROWS", 1)
    assert _post(client, "DEMO-01").status_code == 303
    assert _post(client, "DEMO-01", active="0").status_code == 303
    assert overrides.is_excluded("2026-2027", "DEMO-01", "R06", "") is False


def test_refusal_is_not_audited_as_a_set(client, monkeypatch):
    from app.store import archive
    monkeypatch.setattr(config, "MAX_OVERRIDE_ROWS", 1)
    _post(client, "DEMO-01")
    _post(client, "DEMO-02")
    sets = [e for e in archive.read_audit() if e["event"] == "override_set"]
    assert [e["detail"]["course_code"] for e in sets] == ["DEMO-01"]
