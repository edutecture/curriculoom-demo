from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Sequence
from urllib.parse import urlsplit

import anyio
from starlette.websockets import WebSocket

_CLIENT_JS = """
(() => {
  const url = __URL__;
  const seconds = __RECONNECT__;
  const connect = (isReconnect) => {
    const ws = new WebSocket(url);
    ws.onopen = () => { if (isReconnect) window.location.reload(); };
    ws.onmessage = (event) => {
      if (event.data === "reload") window.location.reload();
    };
    ws.onclose = () => setTimeout(() => connect(true), seconds * 1000);
  };
  connect(false);
})();
"""


def _origin_is_same(headers) -> bool:
    origin = headers.get("origin")
    if not origin:
        return True
    try:
        netloc = urlsplit(origin).netloc
    except ValueError:
        return False
    return netloc == (headers.get("host") or "")


def _js_literal(value: object) -> str:
    return (json.dumps(value)
            .replace("<", "\\u003c")
            .replace(">", "\\u003e")
            .replace("&", "\\u0026")
            .replace(" ", "\\u2028")
            .replace(" ", "\\u2029"))


class HotReload:
    def __init__(self, paths: Sequence[Path | str],
                 reconnect_interval: float = 1.0) -> None:
        self._paths = [str(p) for p in paths]
        self._reconnect_interval = reconnect_interval
        self._subscribers: set[asyncio.Queue[str]] = set()
        self._task: asyncio.Task | None = None

    async def startup(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._watch())

    async def shutdown(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _watch(self) -> None:
        import watchfiles
        async for _changes in watchfiles.awatch(*self._paths):
            self._publish()

    def _publish(self) -> None:
        for queue in list(self._subscribers):
            queue.put_nowait("reload")

    def script(self, url: object) -> str:
        body = (_CLIENT_JS
                .replace("__URL__", _js_literal(str(url)))
                .replace("__RECONNECT__", _js_literal(self._reconnect_interval)))
        return f"<script>{body}</script>"

    async def _push(self, ws: WebSocket, queue: "asyncio.Queue[str]") -> None:
        while True:
            await ws.send_text(await queue.get())

    async def _drain(self, ws: WebSocket) -> None:
        while True:
            message = await ws.receive()
            if message["type"] == "websocket.disconnect":
                return

    async def __call__(self, scope, receive, send) -> None:
        assert scope["type"] == "websocket"
        ws = WebSocket(scope, receive, send)
        if not _origin_is_same(ws.headers):
            await ws.close(code=1008)
            return
        await ws.accept()
        queue: asyncio.Queue[str] = asyncio.Queue()
        self._subscribers.add(queue)
        try:
            async with anyio.create_task_group() as group:
                async def drain() -> None:
                    await self._drain(ws)
                    group.cancel_scope.cancel()

                async def push() -> None:
                    try:
                        await self._push(ws, queue)
                    except Exception:      # noqa: BLE001 — the client is gone
                        pass
                    group.cancel_scope.cancel()

                group.start_soon(push)
                group.start_soon(drain)
        finally:
            self._subscribers.discard(queue)
