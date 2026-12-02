from __future__ import annotations

import re

from fastapi.testclient import TestClient

from app import extensions


def test_live_events_have_a_tone_and_unknown_ones_fall_back(monkeypatch):
    monkeypatch.setattr(extensions, "display_tones", lambda: {})
    from app.web.application import templates
    tone = templates.env.filters["event_tone"]
    assert tone("validated") == "accent"
    assert tone("index_rebuilt") == "na"
    assert tone("something_new") == "na"


def test_the_written_status_has_a_tone_and_unknown_ones_fall_back(monkeypatch):
    monkeypatch.setattr(extensions, "display_tones", lambda: {})
    from app.web.application import templates
    tone = templates.env.filters["dump_tone"]
    assert tone("complete") == "pass"
    assert tone("something_else") == "na"
    assert tone(None) == "na"


def test_an_extension_can_add_tones(monkeypatch):
    monkeypatch.setattr(extensions, "display_tones", lambda: {
        "event": {"imported_elsewhere": "warn"},
        "status": {"half_done": "fail", "complete": "fail"}})
    from app.web.application import templates
    assert templates.env.filters["event_tone"]("imported_elsewhere") == "warn"
    assert templates.env.filters["dump_tone"]("half_done") == "fail"
    assert templates.env.filters["dump_tone"]("complete") == "pass"


def test_audit_page_colours_an_extension_event(tmp_data, monkeypatch):
    monkeypatch.setattr(extensions, "display_tones",
                        lambda: {"event": {"imported_elsewhere": "warn"}})
    from app.main import app
    from app.store import archive
    archive.audit("imported_elsewhere", {"dump_id": "old-run"})
    html = TestClient(app).get("/audit").text
    assert "imported_elsewhere" in html and "old-run" in html
    assert re.search(r'class="chip warn"[^>]*>\s*imported_elsewhere', html)
