from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pathlib import Path

from app import __version__, auth, config
from app.demo import seed as demo_seed
from app.sources import registry as sources_registry
from app.store import archive
from app.ui.assets import asset_url
from app.validation import selection as rule_selection
from app.validation.engine import RULE_GROUPS
from app.web import backends  # noqa: F401  (optional modules, start-up checks)


UI_DIR = Path(__file__).resolve().parent.parent / "ui"

_log = logging.getLogger("curriculoom")


_hot_reload = None


@asynccontextmanager
async def _lifespan(app: FastAPI):
    auth.validate_auth_mode()
    sources_registry.validate_mode()
    rule_selection.validate()
    demo_seed.seed_archive()
    if not config.UI_PASSWORD:
        _log.warning(
            "HTML UI is UNAUTHENTICATED — anyone who can reach it can read the "
            "snapshot data and use any configured integration. Set "
            "CURRICULOOM_UI_PASSWORD (and optionally CURRICULOOM_UI_USER) to require "
            "HTTP Basic auth. This is fine for localhost; do not expose the UI on a "
            "network without it.")
    if _hot_reload is not None:
        await _hot_reload.startup()
    yield
    if _hot_reload is not None:
        await _hot_reload.shutdown()


def _api_pages(ui_open: bool) -> dict:
    return {"docs_url": None, "redoc_url": None,
            "openapi_url": None if ui_open else "/openapi.json"}


app = FastAPI(title="Curriculoom", version=__version__, lifespan=_lifespan,
              **_api_pages(auth.ui_is_open()))
app.mount("/static", StaticFiles(directory=UI_DIR / "static"), name="static")

templates = Jinja2Templates(directory=UI_DIR / "templates")

templates.env.globals["RULE_GROUPS"] = RULE_GROUPS

templates.env.globals["asset_url"] = asset_url
templates.env.globals["is_demo_manifest"] = archive.is_demo_manifest

RECORD_SECTIONS = {"course": "courses", "assessment": "assessments"}


def record_url(dump_id: str, kind: str, record_id) -> str:
    return f"/dumps/{dump_id}/{RECORD_SECTIONS.get(kind or '', 'outline')}/{record_id}"


templates.env.globals["record_url"] = record_url

if config.DEBUG:
    from starlette.routing import WebSocketRoute

    from app.ui.hotreload import HotReload

    _hot_reload = HotReload(paths=[UI_DIR])
    app.router.routes.append(
        WebSocketRoute("/hot-reload", _hot_reload, name="hot-reload"))
    templates.env.globals["DEBUG"] = True
    templates.env.globals["hot_reload"] = _hot_reload

from app.api import register as _register_api  # noqa: E402
_register_api(app)
