from __future__ import annotations

import signal

import pytest
import uvicorn
import uvicorn.main

from app import serve


def _refused(signalnum):
    raise PermissionError(13, "Permission denied")


async def _app(scope, receive, send):
    pass


def _stop_once(server: uvicorn.Server) -> None:
    with server.capture_signals():
        server.handle_exit(signal.SIGTERM, None)


def test_uvicorn_alone_fails_when_the_resend_is_refused(monkeypatch):
    monkeypatch.setattr(signal, "raise_signal", _refused)
    with pytest.raises(PermissionError):
        _stop_once(uvicorn.Server(uvicorn.Config(_app)))


def test_a_refused_resend_is_ignored(monkeypatch):
    monkeypatch.setattr(signal, "raise_signal", _refused)
    serve.tolerate_refused_resend()
    _stop_once(uvicorn.Server(uvicorn.Config(_app)))


def test_an_accepted_signal_and_other_errors_pass_through(monkeypatch):
    seen = []
    monkeypatch.setattr(signal, "raise_signal", seen.append)
    serve.tolerate_refused_resend()
    signal.raise_signal(signal.SIGTERM)
    assert seen == [signal.SIGTERM]

    def broken(signalnum):
        raise ValueError("not a signal")

    monkeypatch.setattr(signal, "raise_signal", broken)
    serve.tolerate_refused_resend()
    with pytest.raises(ValueError):
        signal.raise_signal(signal.SIGTERM)


def test_main_hands_every_argument_to_uvicorn(monkeypatch):
    calls = []
    monkeypatch.setattr(uvicorn.main, "main", lambda **kw: calls.append(kw))
    monkeypatch.setattr(signal, "raise_signal", signal.raise_signal)
    serve.main(["app.main:app", "--port", "8000"])
    assert calls == [{"args": ["app.main:app", "--port", "8000"],
                      "prog_name": "python -m app.serve"}]
