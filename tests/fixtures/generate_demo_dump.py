from __future__ import annotations

import json
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "tests"))

os.environ["CURRICULOOM_BASE_DEFS_ONLY"] = "1"

from app import config  # noqa: E402
from app.store.archive import Dump  # noqa: E402

from builders import V_EXAM, V_TALK, V_TASK, ModelBuilder  # noqa: E402
from test_demo_dump import (  # noqa: E402
    DEMO_COURSE_ID, DEMO_PROGRAMME_NAME, FIXTURE_DUMP_ID, FIXTURE_DUMP_ID_Y2,
)

DUMPS_ROOT = Path(__file__).resolve().parent / "dumps"
FIXTURE_DIR = DUMPS_ROOT / FIXTURE_DUMP_ID
FIXTURE_DIR_Y2 = DUMPS_ROOT / FIXTURE_DUMP_ID_Y2
PROGRAMME_ID = "1000"


def _prosemirror(text: str) -> dict:
    return {"type": "doc",
            "content": [{"type": "paragraph",
                         "content": [{"type": "text", "text": text}]}]}


def build_demo_model(*, curriculum_abbr: str = "DS26",
                     exam_weight: str = "60", group_weight: str = "40") -> dict:
    b = ModelBuilder(programme_id=PROGRAMME_ID, name=DEMO_PROGRAMME_NAME)
    b.model["curricula"]["90412"]["abbreviation"] = curriculum_abbr
    b.ilo("771", "ILO-1", "Demonstrate core knowledge", goal_ids=["99001", "99002"])
    b.ilo("772", "ILO-2", "Apply methods in practice", goal_ids=["99003"])
    b.goal("99001", "A-1", "Explain the foundations", ilos=["771"])
    b.goal("99002", "A-2", "Apply the core methods", ilos=["771"])
    b.goal("99003", "B-1", "Reflect on practice", ilos=["772"])

    b.course(DEMO_COURSE_ID, "Foundations of Demo Studies", goals=["99001", "99002"],
             course_code="DEMO-01")
    b.set_long_text(DEMO_COURSE_ID, "session_overview", exists=True,
                   fetched=True,
                   value=_prosemirror("Session one: introduction and course logistics. "
                                      "This text is only a parsing-path fixture."))
    b.assessment("1201", "Written Exam (Foundations)", DEMO_COURSE_ID, weight=exam_weight,
                 a_type=V_EXAM, goals=["99001"])
    b.assessment("1202", "Group Assignment (Foundations)", DEMO_COURSE_ID, weight=group_weight,
                 a_type=V_TASK, goals=["99002"])

    b.course("1102", "Demo Research Methods", goals=["99003"],
             course_code="DEMO-02")
    b.assessment("1203", "Research Report (Methods)", "1102", weight="100",
                 a_type=V_TALK, goals=["99003"])

    b.course("1103", "Demo Capstone Project", goals=["99001"],
             course_code="DEMO-03")
    b.assessment("1204", "Capstone Report", "1103", weight="100",
                 a_type=V_EXAM, goals=["99001"])
    return b.build()


def demo_manifest(model: dict, *, dump_id: str, year_prefix: str) -> dict:
    return {
        "schema_version": 1,
        "dump_id": dump_id,
        "programme_id": PROGRAMME_ID,
        "label": "demo",
        "started_at": f"{year_prefix}-01-01T00:00:00+00:00",
        "finished_at": f"{year_prefix}-01-01T00:00:30+00:00",
        "status": "complete",
        "source_user": {"name": "Demo Examiner", "email": "demo@example.org"},
        "programme": {"id": PROGRAMME_ID, "name": DEMO_PROGRAMME_NAME},
        "curricula": [{"curriculum_ref": "90412"}],
        "counts": _manifest_counts(model), "requests": [], "errors": [],
    }


def _manifest_counts(model: dict) -> dict:
    counts = dict(model.get("counts", {}))
    out = {k: counts.pop(k) for k in ("outline_rows",) if k in counts}
    out["records"] = len(model["courses"]) + len(model["assessments"])
    return {**out, **counts}


def _write_dump(fixture_dir: Path, dump_id: str, model: dict,
                year_prefix: str) -> dict:
    from app.validation.engine import run_validation

    (fixture_dir / "raw").mkdir(parents=True, exist_ok=True)
    config.AUDIT_LOG = fixture_dir.parent / "_generate_audit.jsonl"
    dump = Dump(fixture_dir)
    dump.write_manifest(demo_manifest(model, dump_id=dump_id, year_prefix=year_prefix))
    dump.write_model(model)
    report = run_validation(dump)
    report["run_at"] = f"{year_prefix}-01-01T00:01:00+00:00"
    dump.write_validation(report)
    config.AUDIT_LOG.unlink(missing_ok=True)

    summary = report["summary"]
    assert summary["rules_run"] > 0, summary
    print(f"{summary['rules_run']} rules; wrote {fixture_dir}")
    print(json.dumps(summary, indent=2))
    return summary


def main() -> int:
    _write_dump(FIXTURE_DIR, FIXTURE_DUMP_ID,
                build_demo_model(curriculum_abbr="DS26",
                                 exam_weight="60", group_weight="40"),
                year_prefix="2026")
    _write_dump(FIXTURE_DIR_Y2, FIXTURE_DUMP_ID_Y2,
                build_demo_model(curriculum_abbr="DS27",
                                 exam_weight="55", group_weight="45"),
                year_prefix="2027")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
