from __future__ import annotations

import os
import pathlib
import shutil

import pytest

import fsguard
from fsguard import SandboxViolation

OUTSIDE = "/nonexistent-fsguard-selftest"


def _dot_dot_escape(tmp_path: pathlib.Path) -> pathlib.Path:
    return tmp_path.joinpath(*[".."] * (len(tmp_path.parts) - 1), OUTSIDE.lstrip("/"))


def test_rail_refuses_every_primitive_outside_the_sandbox():
    with pytest.raises(SandboxViolation):
        shutil.rmtree(OUTSIDE)
    with pytest.raises(SandboxViolation):
        os.remove(OUTSIDE)
    with pytest.raises(SandboxViolation):
        os.unlink(OUTSIDE)
    with pytest.raises(SandboxViolation):
        os.rmdir(OUTSIDE)
    with pytest.raises(SandboxViolation):
        pathlib.Path(OUTSIDE).unlink()
    with pytest.raises(SandboxViolation):
        pathlib.Path(OUTSIDE).rmdir()


def test_ignore_errors_does_not_silence_the_rail():
    with pytest.raises(SandboxViolation):
        shutil.rmtree(OUTSIDE, ignore_errors=True)


def test_dot_dot_cannot_sneak_out(tmp_path):
    with pytest.raises(SandboxViolation):
        shutil.rmtree(_dot_dot_escape(tmp_path))


def test_rail_allows_the_pytest_sandbox(tmp_path):
    victim = tmp_path / "victim"
    victim.mkdir()
    (victim / "f.txt").write_text("x")
    shutil.rmtree(victim)
    assert not victim.exists()
    single = tmp_path / "single.txt"
    single.write_text("x")
    single.unlink()
    assert not single.exists()


def test_fs_allow_widens_explicitly(fs_allow):
    fs_allow(OUTSIDE)
    with pytest.raises(FileNotFoundError):
        shutil.rmtree(OUTSIDE)


def test_refusal_message_names_target_and_roots():
    with pytest.raises(SandboxViolation, match="fsguard-selftest"):
        shutil.rmtree(OUTSIDE)


def test_rail_refuses_chmod_outside_the_sandbox():
    with pytest.raises(SandboxViolation):
        os.chmod(OUTSIDE, 0o700)
    with pytest.raises(SandboxViolation):
        pathlib.Path(OUTSIDE).chmod(0o700)


def test_rail_refuses_fchmod_outside_the_sandbox(tmp_path):
    fd = os.open(__file__, os.O_RDONLY)
    try:
        unchanged = os.fstat(fd).st_mode & 0o7777
        with pytest.raises(SandboxViolation):
            os.fchmod(fd, unchanged)
    finally:
        os.close(fd)
    inside = tmp_path / "f"
    inside.write_text("x")
    fd = os.open(inside, os.O_RDONLY)
    try:
        os.fchmod(fd, 0o600)
    finally:
        os.close(fd)
    assert inside.stat().st_mode & 0o7777 == 0o600


def test_rail_allows_chmod_in_the_sandbox(tmp_path):
    f = tmp_path / "f.txt"
    f.write_text("x")
    f.chmod(0o600)
    assert (f.stat().st_mode & 0o777) == 0o600


def test_chmod_is_judged_by_what_a_link_points_to(tmp_path):
    link = tmp_path / "link"
    link.symlink_to(OUTSIDE)
    with pytest.raises(SandboxViolation):
        os.chmod(link, 0o600)
    with pytest.raises(SandboxViolation):
        link.chmod(0o600)
    link.unlink()
    assert not link.is_symlink()


def test_chmod_through_a_link_inside_the_sandbox_is_allowed(tmp_path):
    target = tmp_path / "target.txt"
    target.write_text("x")
    link = tmp_path / "link"
    link.symlink_to(target)
    os.chmod(link, 0o600)
    assert (target.stat().st_mode & 0o777) == 0o600


def test_the_system_temp_directory_is_not_part_of_the_sandbox(tmp_path_factory):
    sibling = tmp_path_factory.getbasetemp().parent / "nonexistent-fsguard-selftest-sibling"
    with pytest.raises(SandboxViolation):
        os.remove(sibling)
    with pytest.raises(SandboxViolation):
        os.rmdir(sibling)
    with pytest.raises(SandboxViolation):
        os.chmod(sibling, 0o700)


def test_temp_files_land_inside_the_sandbox(tmp_path_factory):
    import tempfile
    base = tmp_path_factory.getbasetemp().resolve()
    assert base in pathlib.Path(tempfile.gettempdir()).resolve().parents
    with tempfile.TemporaryDirectory() as folder:
        assert base in pathlib.Path(folder).resolve().parents
    assert not os.path.exists(folder)


def test_a_trailing_dot_dot_names_the_parent(tmp_path_factory):
    base = tmp_path_factory.getbasetemp()
    assert fsguard._is_allowed(base) is True
    assert fsguard._is_allowed(base / "..") is False
    assert fsguard._is_allowed(str(base) + "/..") is False
    assert fsguard._is_allowed(str(base) + "/../") is False
    assert fsguard._is_allowed(base / "x" / "..") is True
    assert fsguard._is_allowed(str(base) + "/.") is True


def test_a_trailing_slash_follows_a_link_out(tmp_path):
    link = tmp_path / "dirlink"
    link.symlink_to(OUTSIDE)
    assert fsguard._is_allowed(link) is True
    assert fsguard._is_allowed(str(link) + "/") is False
    assert fsguard._is_allowed(str(link) + "/.") is False
    with pytest.raises(SandboxViolation):
        os.rmdir(str(link) + "/")


def test_a_relative_name_is_judged_against_its_directory_fd(tmp_path):
    inside = os.open(tmp_path, os.O_RDONLY)
    outside = os.open("/", os.O_RDONLY)
    try:
        assert fsguard._is_allowed("victim", inside) is True
        assert fsguard._is_allowed(OUTSIDE.lstrip("/"), outside) is False
        with pytest.raises(SandboxViolation):
            os.rmdir(OUTSIDE.lstrip("/"), dir_fd=outside)
        (tmp_path / "victim").mkdir()
        os.rmdir("victim", dir_fd=inside)
        assert not (tmp_path / "victim").exists()
    finally:
        os.close(inside)
        os.close(outside)


def test_fd_lookup_falls_back_and_fails_closed(tmp_path, monkeypatch):
    def unavailable(_fd):
        raise OSError("not available on this platform")

    fd = os.open(tmp_path, os.O_RDONLY)
    try:
        monkeypatch.setattr(fsguard, "_FD_RESOLVERS",
                            [unavailable, lambda _fd: str(tmp_path)])
        assert fsguard._is_allowed("victim", fd) is True
        monkeypatch.setattr(fsguard, "_FD_RESOLVERS", [unavailable, unavailable])
        assert fsguard._is_allowed("victim", fd) is False
        assert fsguard._is_allowed(fd) is False
    finally:
        os.close(fd)


MOVERS = [
    ("os.rename", lambda s, d: os.rename(s, d)),
    ("os.replace", lambda s, d: os.replace(s, d)),
    ("Path.rename", lambda s, d: pathlib.Path(s).rename(d)),
    ("Path.replace", lambda s, d: pathlib.Path(s).replace(d)),
    ("shutil.move", lambda s, d: shutil.move(s, d)),
]
MOVER_IDS = [name for name, _ in MOVERS]


@pytest.mark.parametrize("name,move", MOVERS, ids=MOVER_IDS)
def test_rail_refuses_move_with_both_ends_outside(name, move):
    with pytest.raises(SandboxViolation):
        move(OUTSIDE + "-src", OUTSIDE + "-dst")


@pytest.mark.parametrize("name,move", MOVERS, ids=MOVER_IDS)
def test_rail_refuses_move_from_outside_into_the_sandbox(name, move, tmp_path):
    with pytest.raises(SandboxViolation, match="fsguard-selftest"):
        move(OUTSIDE + "-src", tmp_path / "dst")


@pytest.mark.parametrize("name,move", MOVERS, ids=MOVER_IDS)
def test_rail_refuses_move_from_the_sandbox_to_outside(name, move, tmp_path):
    with pytest.raises(SandboxViolation, match="fsguard-selftest"):
        move(tmp_path / "src", OUTSIDE + "-dst")


@pytest.mark.parametrize("name,move", MOVERS, ids=MOVER_IDS)
def test_dot_dot_cannot_sneak_a_move_out(name, move, tmp_path):
    sneaky = _dot_dot_escape(tmp_path)
    with pytest.raises(SandboxViolation):
        move(tmp_path / "src", sneaky)


@pytest.mark.parametrize("name,move", MOVERS, ids=MOVER_IDS)
def test_rail_allows_moves_inside_the_sandbox(name, move, tmp_path):
    src = tmp_path / "src.txt"
    src.write_text("x")
    dst = tmp_path / "dst.txt"
    move(src, dst)
    assert not src.exists() and dst.read_text() == "x"


def test_rail_refuses_the_dir_fd_spelling_too(tmp_path):
    fd = os.open(tmp_path, os.O_RDONLY)
    try:
        with pytest.raises(SandboxViolation):
            os.rename("missing", OUTSIDE + "-dst", src_dir_fd=fd)
        (tmp_path / "a").write_text("x")
        os.rename("a", "b", src_dir_fd=fd, dst_dir_fd=fd)
        assert (tmp_path / "b").exists()
    finally:
        os.close(fd)


def test_fs_allow_widens_moves_explicitly(fs_allow):
    fs_allow(OUTSIDE + "-src")
    fs_allow(OUTSIDE + "-dst")
    with pytest.raises(OSError):
        os.rename(OUTSIDE + "-src", OUTSIDE + "-dst")
