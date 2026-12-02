from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from starlette.applications import Starlette
from starlette.routing import WebSocketRoute
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.ui.hotreload import HotReload

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def reloader(tmp_path):
    return HotReload(paths=[tmp_path])


@pytest.fixture
def ws_client(reloader):
    app = Starlette(routes=[
        WebSocketRoute("/hot-reload", reloader, name="hot-reload")])
    return TestClient(app)


def test_script_quotes_the_url_rather_than_interpolating_it_raw(reloader):
    assert '"a\\"b"' in reloader.script('a"b')


def test_script_escapes_markup_json_dumps_leaves_alone(reloader):
    script = reloader.script("ws://h/x</script><script>alert(1)</script>")
    assert script.count("</script") == 1
    assert script.endswith("</script>")
    assert "\\u003c/script\\u003e" in script
    assert "<!--" not in reloader.script("ws://h/x<!--y")
    assert "&" not in reloader.script("ws://h/x?a=1&b=2")


def test_script_escapes_js_line_terminators(reloader):
    assert "\u2028" not in reloader.script("ws://h/a\u2028b")
    assert "\u2029" not in reloader.script("ws://h/a\u2029b")
    assert "\\u2028" in reloader.script("ws://h/a\u2028b")


def test_a_cross_origin_handshake_is_refused(ws_client, reloader):
    with pytest.raises(WebSocketDisconnect) as excinfo:
        with ws_client.websocket_connect(
                "/hot-reload", headers={"Origin": "http://evil.example"}):
            pass
    assert excinfo.value.code == 1008
    assert reloader._subscribers == set()


def _wait_subscribed(reloader, timeout=3.0):
    import time
    end = time.monotonic() + timeout
    while not reloader._subscribers and time.monotonic() < end:
        time.sleep(0.01)
    assert reloader._subscribers


def _handshake_roundtrip(ws_client, reloader, **kwargs):
    with ws_client.websocket_connect("/hot-reload", **kwargs) as ws:
        _wait_subscribed(reloader)
        reloader._publish()
        assert ws.receive_text() == "reload"
    assert reloader._subscribers == set()


def test_a_same_origin_handshake_is_accepted(ws_client, reloader):
    _handshake_roundtrip(ws_client, reloader, headers={"Origin": "http://testserver"})


def test_an_origin_less_handshake_is_accepted(ws_client, reloader):
    _handshake_roundtrip(ws_client, reloader)


def test_shutdown_without_startup_is_a_no_op(reloader):
    asyncio.run(reloader.shutdown())
    assert reloader._task is None


_WIRING_PROBE = r"""
import json
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
import app.main as m
from app.web import application

client = TestClient(m.app)
body = client.get("/").text
try:
    with client.websocket_connect(
            "/hot-reload", headers={"Origin": "http://evil.example"}):
        cross_origin = "accepted"
except WebSocketDisconnect as exc:
    cross_origin = exc.code
print(json.dumps({
    "type": f"{type(application._hot_reload).__module__}.{type(application._hot_reload).__qualname__}",
    "script": application._hot_reload.script("ws://testserver/hot-reload"),
    "body": body,
    "cross_origin": cross_origin,
}))
"""


def test_debug_wires_the_in_house_reloader_not_arel(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("CURRICULOOM_")}
    env.update({
        "CURRICULOOM_DEBUG": "1",
        "CURRICULOOM_DATA": str(data),
        "CURRICULOOM_ALLOWED_HOSTS": "*",
    })
    proc = subprocess.run(
        [sys.executable, "-c", _WIRING_PROBE], cwd=PROJECT_ROOT, env=env,
        capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr
    probe = json.loads(proc.stdout.strip().splitlines()[-1])

    assert probe["type"] == "app.ui.hotreload.HotReload"
    assert probe["script"] in probe["body"]
    assert '"ws://testserver/hot-reload"' in probe["body"]
    assert probe["cross_origin"] == 1008


def test_many_connect_close_cycles_never_leak_a_cancellation(ws_client, reloader):
    for _ in range(150):
        _handshake_roundtrip(ws_client, reloader)
