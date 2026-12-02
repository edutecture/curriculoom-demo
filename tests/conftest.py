from __future__ import annotations

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import pytest  # noqa: E402

from fsguard import SandboxViolation, _fs_guard, fs_allow  # noqa: E402,F401

from app import config  # noqa: E402
from app.store.archive import Dump  # noqa: E402

pytest_plugins: list[str] = []
for _plugin in sorted((PROJECT_ROOT / "tests").glob("*/*_fixtures.py")):
    if str(_plugin.parent) not in sys.path:
        sys.path.insert(0, str(_plugin.parent))
    pytest_plugins.append(_plugin.stem)

from builders import ModelBuilder, V_EXAM, V_NONE, V_TALK, V_TASK, record_of  # noqa: E402


@pytest.fixture(autouse=True)
def _allow_any_host(monkeypatch):
    monkeypatch.setattr(config, "ALLOWED_HOSTS", ("*",))


def _point_config_at(patch: pytest.MonkeyPatch, data: Path) -> None:
    patch.setattr(config, "DATA_DIR", data)
    patch.setattr(config, "DUMPS_DIR", data / "dumps")
    patch.setattr(config, "INDEX_DB", data / "index.sqlite")
    patch.setattr(config, "OVERRIDES_DB", data / "overrides.sqlite")
    patch.setattr(config, "AUDIT_LOG", data / "audit.jsonl")
    patch.setattr(config, "REPORTS_DIR", data / "reports")


@pytest.fixture(scope="session", autouse=True)
def _session_data_dir(tmp_path_factory, _fs_guard):
    data = tmp_path_factory.mktemp("session-data")
    patch = pytest.MonkeyPatch()
    patch.setenv("CURRICULOOM_DATA", str(data))
    patch.setenv("CURRICULOOM_OVERRIDES_DB", str(data / "overrides.sqlite"))
    patch.setenv("CURRICULOOM_REPORTS", str(data / "reports"))
    _point_config_at(patch, data)
    yield data
    patch.undo()


@pytest.fixture(autouse=True)
def _no_job_outlives_its_test(monkeypatch):
    yield
    import threading
    import time
    deadline = time.monotonic() + 30
    workers = [t for t in threading.enumerate()
               if t.name.startswith(("snapshot-", "report-"))]
    for worker in workers:
        worker.join(timeout=max(deadline - time.monotonic(), 0))
    alive = [t.name for t in workers if t.is_alive()]
    assert not alive, f"background job(s) outlived the test: {alive}"


@pytest.fixture
def tmp_data(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    _point_config_at(monkeypatch, data)
    return data


def small_model_dict() -> dict:
    b = ModelBuilder()
    b.ilo("771", "ILO-1", "Demonstrate core knowledge", goal_ids=["99001", "99002"])
    b.goal("99001", "A-1", "Explain the foundations", ilos=["771"])
    b.goal("99002", "A-2", "Apply the methods", ilos=["771"])
    b.goal("99003", "B-1", "Reflect on practice", ilos=["771"])
    b.course("201", "Course Alpha", goals=["99001", "99002"], course_code="DEMO-01")
    b.course("202", "Course Beta", goals=["99003"], course_code="DEMO-02")
    b.assessment("301", "Exam Alpha", "201", weight="60",
                 implementation="Individual", mandatory="Yes", resit="Yes",
                 min_grade=V_NONE, a_type=V_EXAM,
                 goals=["99001"])
    b.assessment("302", "Team project Alpha", "201", weight="40",
                 implementation="Group", mandatory="Yes", resit="No",
                 min_grade=V_NONE, a_type=V_TASK,
                 goals=["99002"])
    b.assessment("303", "Essay Beta", "202", weight="50",
                 implementation="Individual", mandatory="Yes", resit="Yes",
                 a_type=V_TASK, goals=["99003"])
    b.assessment("304", "Presentation Beta", "202", weight="50",
                 implementation="Individual", mandatory="Yes", resit="Yes",
                 a_type=V_TALK, goals=["99003"])
    b.assessment("305", "Quiz Beta (formative)", "202", weight="0",
                 implementation="Individual")
    return b.build()


def flagged_model_dict() -> dict:
    model = small_model_dict()
    for assessment, weight in (("302", "30"), ("303", "40")):
        record_of(model, assessment)["fields"]["assessment_weight_percent"]["value"] = weight
    return model


@pytest.fixture
def small_model() -> dict:
    return small_model_dict()


def write_dump(dump_id: str, model: dict | None = None,
               manifest: dict | None = None,
               validation: dict | None = None) -> Dump:
    path = config.DUMPS_DIR / dump_id
    (path / "raw").mkdir(parents=True, exist_ok=True)
    dump = Dump(path)
    if manifest is None:
        manifest = {
            "schema_version": 1, "dump_id": dump_id, "programme_id": "100",
            "label": "synth", "started_at": "2026-09-14T00:00:00+00:00",
            "finished_at": "2026-09-14T00:00:30+00:00", "status": "complete",
            "source_user": {"name": "Test User", "email": "test@example.org"},
            "programme": {"id": "100", "name": "Test Programme"},
            "curricula": [{"curriculum_ref": "90412"}],
            "counts": {}, "requests": [], "errors": [],
        }
    dump.write_manifest(manifest)
    if model is not None:
        dump.write_model(model)
    if validation is not None:
        dump.write_validation(validation)
    return dump


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def run(mod, builder):
    from app.validation.context import ModelContext
    return mod.run(ModelContext(builder.build()))


def by_scope(findings) -> dict:
    out = {f.scope: f for f in findings}
    assert len(out) == len(findings), "unexpected duplicate scopes in this test"
    return out


def long_text_body(*nodes) -> dict:
    return {"type": "doc", "content": list(nodes)}


def long_text_para(text=None) -> dict:
    if text is None:
        return {"type": "paragraph"}
    return {"type": "paragraph", "content": [{"type": "text", "text": text}]}


def msg_finding(rule_id, status, scope, scope_name, message, evidence=None):
    return {"rule_id": rule_id, "status": status, "scope": scope,
            "scope_name": scope_name, "message": message,
            "evidence": evidence if evidence is not None else {}}


def msg_actionable(f):
    import re
    assert re.search(r"\[[^\]]+\]", f), f"no bracketed placeholder: {f!r}"
    assert "Review check R" in f, f"rule not cited: {f!r}"
    return f
