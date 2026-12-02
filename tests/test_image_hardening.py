import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = (ROOT / "docker" / "Dockerfile").read_text()
ENTRYPOINT = (ROOT / "docker" / "entrypoint.sh").read_text()


def _code(text):
    return "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))


def _purge_passes():
    code = _code(APP).replace("\\\n", " ")
    return [m.group(1).split() for m in
            re.finditer(r"dpkg --purge --force-all --no-triggers\s+(.*?)\s*>/dev/null", code)]


def test_purge_layer_removes_the_cve_carrying_packages():
    purged = {p for pas in _purge_passes() for p in pas}
    for pkg in ("perl-base", "util-linux", "libblkid1", "ncurses-bin", "libtinfo6",
                "gzip", "libacl1"):
        assert pkg in purged, pkg


def test_purge_passes_are_ordered_util_linux_before_coreutils():
    passes = _purge_passes()
    assert len(passes) == 3
    assert "util-linux" in passes[0]
    assert "libtinfo6" in passes[1]
    assert "coreutils" in passes[2] and "libacl1" in passes[2]


def test_nothing_that_needs_the_purged_tools_runs_after_the_purge():
    code = _code(APP)
    head, _, tail = code.partition("dpkg --purge")
    assert tail, "purge layer missing"
    after = tail.split("python3 -c", 1)[1]
    for tool in ("useradd", "groupadd", "chown", "chmod", "pip install", "apt-get", "tar "):
        assert tool not in after, f"{tool} runs after the purge"
    assert "useradd" in head and "chmod +x" in head and "pip install" in head


def test_python_base_is_digest_pinned_and_zlib_upgraded_before_the_purge():
    froms = re.findall(r"^FROM (\S+)", _code(APP), re.M)
    pins = [f for f in froms if f.startswith("python:3.12-slim@sha256:")]
    assert len(pins) == 2 and len(set(pins)) == 1, froms
    code = _code(APP)
    up = code.index("--only-upgrade zlib1g")
    assert up < code.index("dpkg --purge"), "zlib upgrade must run while apt still works"


def test_purge_layer_keeps_the_runtime():
    purged = {p for pas in _purge_passes() for p in pas}
    for keep in ("python3", "dash", "libc6", "libssl3t64", "zlib1g", "libsqlite3-0",
                 "libffi8", "libexpat1"):
        assert keep not in purged, keep
    assert re.search(r'python3 -c "import [^"]*sqlite3[^"]*fastapi[^"]*"', _code(APP))
    assert ENTRYPOINT.startswith("#!/bin/sh")
    assert "COPY --from=typst /usr/local/bin/typst /usr/local/bin/typst" in APP


def test_the_image_carries_its_licence_and_notices():
    code = _code(APP)
    assert "COPY LICENSE.md THIRD-PARTY.md ./" in code
    assert ("COPY --from=typst /usr/local/share/licenses/typst/ "
            "/usr/local/share/licenses/typst/") in code
    for name in ("LICENSE", "NOTICE"):
        assert f"typst-x86_64-unknown-linux-musl/{name}" in code
    for name in ("LICENSE.md", "THIRD-PARTY.md"):
        assert (ROOT / name).is_file()
        assert name not in (ROOT / ".dockerignore").read_text().split()
