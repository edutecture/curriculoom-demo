from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_data):
    from app.main import app
    return TestClient(app)


_SESSION_MARKERS = ("secret-token=", "marker-secret=", "'authorization': '")


def _assert_no_session_leak(text: str) -> None:
    low = text.lower()
    for marker in _SESSION_MARKERS:
        assert marker not in low, f"credential material leaked: {marker!r}"


def test_courses_empty_state(client):
    r = client.get("/courses")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert "No courses yet" in r.text
    _assert_no_session_leak(r.text)


def test_unknown_course_is_404_on_empty(client):
    r = client.get("/courses/DEMO-101")
    assert r.status_code == 404
    r2 = client.get("/courses/DEMO-101/diff")
    assert r2.status_code == 404


from test_demo_dump import demo_client, demo_data  # noqa: E402,F401


def test_course_page_groups_rules_by_section(demo_client):
    import html
    from app.validation.engine import RULE_GROUPS
    reviewer = html.escape(RULE_GROUPS["reviewer"])
    consistency = html.escape(RULE_GROUPS["consistency"])
    r = demo_client.get("/courses/DEMO-02")
    assert r.status_code == 200
    assert reviewer in r.text
    assert consistency in r.text
    assert r.text.index(reviewer) < r.text.index("<h3>R")
    assert r.text.index(reviewer) < r.text.index(consistency)
