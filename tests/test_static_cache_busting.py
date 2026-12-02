from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.ui.assets import asset_url

STATIC_HREF = re.compile(r"""(?:src|href)=["'](/static/[^"']+)["']""")


@pytest.fixture
def client(tmp_data, monkeypatch):
    monkeypatch.setattr(config, "AUTH_MODE", "")
    monkeypatch.setattr(config, "UI_PASSWORD", "")
    monkeypatch.setattr(config, "DEBUG", False)
    return TestClient(app)


def test_asset_url_is_a_stable_content_hash():
    url = asset_url("app.css")
    assert url.startswith("/static/app.css?v=")
    token = url.split("?v=", 1)[1]
    assert re.fullmatch(r"[0-9a-f]+", token), token
    assert asset_url("app.css") == url


def test_every_rendered_static_url_resolves(client):
    html = client.get("/").text
    urls = STATIC_HREF.findall(html)
    assert urls, "no /static references found — did the markup change?"
    for url in urls:
        assert client.get(url).status_code == 200, f"{url} does not resolve"


def test_every_static_reference_is_versioned(client):
    html = client.get("/").text
    urls = STATIC_HREF.findall(html)
    assert urls, "no /static references found — did the markup change?"
    unversioned = [u for u in urls if "?v=" not in u]
    assert not unversioned, f"unversioned static assets: {unversioned}"


@pytest.mark.parametrize("path", ["/"])
def test_forms_js_is_referenced(client, path):
    html = client.get(path).text
    assert "/static/forms.js?v=" in html, (
        f"{path} does not reference /static/forms.js?v= — dropping this "
        "reference silently disables every data-autosubmit control, "
        "including the acknowledgement checkbox.")
