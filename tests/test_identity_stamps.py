from __future__ import annotations

import json

from app.store import archive


def test_audit_entries_hold_only_the_event_account_and_detail(tmp_data):
    entry = archive.audit("something_happened", {"k": "v"})
    assert set(entry) == {"ts", "event", "source_user", "detail"}
    line = json.loads((tmp_data / "audit.jsonl").read_text().splitlines()[-1])
    assert set(line) == {"ts", "event", "source_user", "detail"}
    assert line["event"] == "something_happened"
