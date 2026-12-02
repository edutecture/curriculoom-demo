from __future__ import annotations

import shutil
from pathlib import Path

from app.store import archive
from app.store.overrides import set_override
from app.validation import selection
from app.web.views.findings import _dump_year, _report_vm

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "dumps"

KEYS_AT_TAG = {
    ('DEMO-01', 'R01', ''),
    ('DEMO-01', 'R02', 'assessment:Group Assignment (Foundations)'),
    ('DEMO-01', 'R02', 'assessment:Written Exam (Foundations)'),
    ('DEMO-01', 'R03', 'assessment:Group Assignment (Foundations)'),
    ('DEMO-01', 'R03', 'assessment:Written Exam (Foundations)'),
    ('DEMO-01', 'R09', ''),
    ('DEMO-01', 'R10', ''),
    ('DEMO-02', 'R01', ''),
    ('DEMO-02', 'R02', 'assessment:Research Report (Methods)'),
    ('DEMO-02', 'R03', 'assessment:Research Report (Methods)'),
    ('DEMO-02', 'R09', ''),
    ('DEMO-02', 'R10', ''),
    ('DEMO-03', 'R01', ''),
    ('DEMO-03', 'R02', 'assessment:Capstone Report'),
    ('DEMO-03', 'R03', 'assessment:Capstone Report'),
    ('DEMO-03', 'R09', ''),
    ('DEMO-03', 'R10', ''),
}


def test_acknowledgements_seeded_at_the_tag_names_still_match(tmp_data):
    shutil.copytree(FIXTURES, tmp_data / "dumps", dirs_exist_ok=True)
    dumps = archive.list_dumps()
    assert len(dumps) == 2
    for dump in dumps:
        year = _dump_year(dump, dump.model())
        for code, rule, key in KEYS_AT_TAG:
            set_override(year, code, rule, key, actor="test")
    offered = matched = 0
    for dump in dumps:
        vm = _report_vm(dump)
        for rule in vm["rules"]:
            for f in rule["findings"]:
                if not f["can_exclude"]:
                    continue
                offered += 1
                assert (f["course_code"], f["rule_id"], f["finding_key"]) in KEYS_AT_TAG, f
                matched += f["excluded"]
    in_build = {rule for _c, rule, _k in KEYS_AT_TAG} & set(selection.selected_ids())
    assert (offered > 0) == bool(in_build), (offered, in_build)
    assert matched == offered
