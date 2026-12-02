from __future__ import annotations

import re
from pathlib import Path

import pytest

TEMPLATES = Path(__file__).resolve().parent.parent / "app" / "ui" / "templates"

_INLINE_SCRIPT = re.compile(r"<script(?![^>]*(?<![\w-])src\s*=)[^>]*>", re.I)

_INLINE_HANDLER = re.compile(r"(?<![\w-])on[a-z]+\s*=", re.I)

_INLINE_STYLE = re.compile(r"(?<![\w-])style\s*=", re.I)

_ALLOWED_SAFE = {
    ("base.html",
     "{% if DEBUG %}{{ hot_reload.script(url_for('hot-reload')) | safe }}{% endif %}"),
}


def _registered_template_dirs() -> list[Path]:
    from app.web.application import templates

    def walk(loader):
        if loader is None:
            return
        for sub in getattr(loader, "loaders", ()):
            yield from walk(sub)
        for d in getattr(loader, "searchpath", ()) or ():
            yield Path(d)

    return list(walk(templates.env.loader))


def _template_files() -> list[Path]:
    files = sorted(TEMPLATES.glob("*.html"))
    for directory in _registered_template_dirs():
        if directory.resolve() != TEMPLATES.resolve():
            files += sorted(directory.glob("*.html"))
    assert files, f"no templates found under {TEMPLATES}"
    return files


@pytest.mark.parametrize("path", _template_files(), ids=lambda p: p.name)
def test_no_inline_script(path):
    hits = _INLINE_SCRIPT.findall(path.read_text(encoding="utf-8"))
    assert not hits, (
        f"{path.name} contains an inline <script>. The CSP is "
        "script-src 'self', so it will never execute in a browser. Move it to "
        "app/ui/static/<name>.js and load it with "
        "<script src=\"{{ asset_url('<name>.js') }}\" defer></script>.")


@pytest.mark.parametrize("path", _template_files(), ids=lambda p: p.name)
def test_no_inline_event_handler(path):
    text = path.read_text(encoding="utf-8")
    hits = _INLINE_HANDLER.findall(text)
    assert not hits, (
        f"{path.name} contains an inline event handler ({hits}). The CSP is "
        "script-src 'self', so it will never fire. For a control that submits "
        "its own form, add data-autosubmit — app/ui/static/forms.js wires it.")


@pytest.mark.parametrize("path", _template_files(), ids=lambda p: p.name)
def test_no_hx_on_or_javascript_urls(path):
    text = path.read_text(encoding="utf-8")
    assert "hx-on" not in text, f"{path.name} uses hx-on (needs unsafe-eval)"
    assert "javascript:" not in text, f"{path.name} uses a javascript: URL"


@pytest.mark.parametrize("path", _template_files(), ids=lambda p: p.name)
def test_no_inline_style_attribute(path):
    hits = _INLINE_STYLE.findall(path.read_text(encoding="utf-8"))
    assert not hits, (
        f"{path.name} contains {len(hits)} style= attribute(s). The CSP is "
        "style-src 'self' with no 'unsafe-inline', so they will be dropped. Add "
        "a class to app/ui/static/app.css instead.")


@pytest.mark.parametrize("path", _template_files(), ids=lambda p: p.name)
def test_autoescape_is_never_bypassed(path):
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if "|safe" in stripped.replace(" ", "") or "Markup" in stripped:
            assert (path.name, stripped) in _ALLOWED_SAFE, (
                f"{path.name}: unreviewed autoescape bypass:\n  {stripped}\n"
                "If it is genuinely safe, add it to _ALLOWED_SAFE with a reason.")


def test_inline_script_regex_rejects_data_src_disguise():
    assert _INLINE_SCRIPT.findall(
        '<script data-src="/x.js">inline()</script>')
    assert not _INLINE_SCRIPT.findall(
        '<script src="{{ asset_url(\'htmx.min.js\') }}" defer></script>')


def test_htmx_indicator_styles_are_disabled(tmp_data, monkeypatch):
    import html
    import json

    from fastapi.testclient import TestClient

    from app import config
    from app.main import app

    monkeypatch.setattr(config, "AUTH_MODE", "")
    monkeypatch.setattr(config, "UI_PASSWORD", "")
    body = TestClient(app).get("/").text
    head = body[:body.index("</head>")]
    m = re.search(r"<meta name=\"htmx-config\" content='([^']*)'>", head)
    assert m, "base.html lost the htmx-config meta"
    assert json.loads(html.unescape(m.group(1))) == {
        "includeIndicatorStyles": False}
    assert m.start() < head.index("htmx.min.js"), (
        "the htmx-config meta must come before the htmx script")
    assert "{#" not in head and "#}" not in head

    css = (TEMPLATES.parent / "static" / "app.css").read_text(encoding="utf-8")
    assert re.search(r"(?m)^\.htmx-indicator\s*\{[^}]*display:\s*none", css), (
        "app.css must hide .htmx-indicator itself now that htmx does not")
    assert ".htmx-request .htmx-indicator" in css


def test_inline_style_regex_catches_unquoted_and_ignores_lookalikes():
    assert _INLINE_STYLE.findall('<p style=color:red>x</p>')
    assert _INLINE_STYLE.findall('<p style = "color:red">x</p>')
    assert _INLINE_STYLE.findall("<p STYLE='color:red'>x</p>")
    assert not _INLINE_STYLE.findall('<p data-style="x">x</p>')
    assert not _INLINE_STYLE.findall('<link rel="stylesheet" href="a.css">')
