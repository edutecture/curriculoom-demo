from __future__ import annotations

import csv
import io
import json
import sys
import zipfile

import pytest
from fastapi.testclient import TestClient

from app import config
from app.store import archive
from app.validation import selection
from app.validation.engine import discover_rules, run_validation
from test_demo_dump import FIXTURE_DUMP_ID, demo_data  # noqa: F401

SUBSET = "R04,R05,R12,R06,R07"
SUBSET_IDS = {"R04", "R05", "R12", "R06", "R07"}
RULE_PKG = "app.validation.rules."


@pytest.fixture
def client(demo_data):  # noqa: F811
    from app.main import app
    return TestClient(app)


def test_available_ids_match_rule_modules():
    assert selection.available_ids() == sorted(m.RULE["id"] for m in discover_rules())
    assert selection.available_ids()


def test_parsing(monkeypatch):
    allids = frozenset(selection.available_ids())
    for v in ("", "all", " ALL "):
        monkeypatch.setattr(config, "RULES", v)
        assert selection.selected_ids() == allids
    monkeypatch.setattr(config, "RULES", "none")
    assert selection.selected_ids() == frozenset()
    monkeypatch.setattr(config, "RULES", " r04, R05 ")
    assert selection.selected_ids() == {"R04", "R05"}
    monkeypatch.setattr(config, "RULES", "R04,R99")
    with pytest.raises(ValueError, match="R99"):
        selection.selected_ids()


def test_empty_set_runs_nothing_and_is_na(demo_data):  # noqa: F811
    dump = archive.get_dump(FIXTURE_DUMP_ID)
    rep = run_validation(dump, set())
    assert rep["rules"] == []
    assert rep["summary"]["rules_run"] == 0
    assert rep["summary"]["worst"] == "na"
    assert rep["rules_selected"] == []


def test_none_uses_config_and_subset_imports_only_those(demo_data, monkeypatch):  # noqa: F811
    dump = archive.get_dump(FIXTURE_DUMP_ID)
    for name in [n for n in sys.modules if n.startswith(RULE_PKG)]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setattr(config, "RULES", SUBSET)
    rep = run_validation(dump)
    assert {r["id"] for r in rep["rules"]} == SUBSET_IDS
    imported = {n[len(RULE_PKG):][:3] for n in sys.modules if n.startswith(RULE_PKG)}
    assert imported == {i.lower() for i in SUBSET_IDS}
    rep = run_validation(dump, {"R06", "R99"})
    assert [r["id"] for r in rep["rules"]] == ["R06"]


def test_dump_validation_filters_and_recomputes(demo_data, monkeypatch):  # noqa: F811
    dump = archive.get_dump(FIXTURE_DUMP_ID)
    full = dump.validation()
    assert full["summary"]["rules_run"] == len(selection.available_ids())
    monkeypatch.setattr(config, "RULES", SUBSET)
    sel = dump.validation()
    assert {r["id"] for r in sel["rules"]} == SUBSET_IDS
    assert sel["summary"]["rules_run"] == 5
    assert sel["summary"]["findings"] == sum(len(r["findings"]) for r in sel["rules"])
    assert sel["rules_selected"] == full["rules_selected"]
    assert sel["rules_not_run"] == [] and sel["summary"]["complete"] is True
    monkeypatch.setattr(config, "RULES", "none")
    none = dump.validation()
    assert none["rules"] == [] and none["summary"]["worst"] == "na"


def test_all_surfaces_agree(client, demo_data, monkeypatch):  # noqa: F811
    monkeypatch.setattr(config, "RULES", SUBSET)
    monkeypatch.setattr(config, "API_TOKEN", "tok")
    r = client.get("/api/v1/rules", headers={"Authorization": "Bearer tok"})
    assert {x["id"] for x in r.json()["data"]["rules"]} == SUBSET_IDS

    r = client.get(f"/dumps/{FIXTURE_DUMP_ID}/findings.csv")
    rows = list(csv.reader(io.StringIO(r.text)))
    text = "\n".join(",".join(x) for x in rows[1:])
    assert len(rows) > 1
    ids = {c for row in rows[1:] for c in row if c.startswith("R") and len(c) == 3 and c[1:].isdigit()}
    assert ids and ids <= SUBSET_IDS

    md = client.get(f"/dumps/{FIXTURE_DUMP_ID}/actions.md?status=").text
    for rid in set(selection.available_ids()) - SUBSET_IDS:
        assert f"{rid} " not in md and f"{rid}:" not in md

    z = client.get(f"/dumps/{FIXTURE_DUMP_ID}/export.zip")
    zf = zipfile.ZipFile(io.BytesIO(z.content))
    rep = json.loads(zf.read(f"{FIXTURE_DUMP_ID}/validation.json"))
    assert {x["id"] for x in rep["rules"]} == SUBSET_IDS
    assert rep["summary"]["rules_run"] == 5
    assert text is not None


def test_disabled_rule_findings_absent_from_html(client, demo_data, monkeypatch):  # noqa: F811
    dump = archive.get_dump(FIXTURE_DUMP_ID)
    full = dump.validation()
    monkeypatch.setattr(config, "RULES", SUBSET)
    html = client.get(f"/dumps/{FIXTURE_DUMP_ID}/validation").text
    html_on = client.get(f"/dumps/{FIXTURE_DUMP_ID}/validation").text
    assert html_on == html
    kept_titles = {r["title"] for r in full["rules"] if r["id"] in SUBSET_IDS}
    for rule in full["rules"]:
        if rule["id"] in SUBSET_IDS:
            assert rule["title"] in html
        elif rule["title"] not in kept_titles:
            assert rule["title"] not in html, rule["id"]
