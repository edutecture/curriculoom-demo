from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

TRACE = "Traceback (most recent call last): File /srv/app/x.py line 9 in boom"


@pytest.fixture
def client(tmp_data):
    from app.main import app
    return TestClient(app)


def _crash_event():
    from app.store import archive
    archive.audit("rule_crashed", {
        "dump_id": "d1", "rule_id": "R98",
        "error": "ValueError: secret detail",
        "traceback": TRACE})


@pytest.mark.parametrize("path", ["/audit", "/"])
def test_rule_crashed_shows_only_rule_id_and_error_type(client, path):
    _crash_event()
    html = client.get(path).text
    assert "rule_crashed" in html
    assert "R98" in html and "ValueError" in html
    assert "Traceback" not in html
    assert "/srv/app/x.py" not in html
    assert "secret detail" not in html


def test_other_events_keep_their_detail(client):
    from app.store import archive
    archive.audit("note", {"what": "kept-detail"})
    assert "kept-detail" in client.get("/audit").text
