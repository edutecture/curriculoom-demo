from __future__ import annotations

import os
import pathlib
import shutil
import tempfile

import pytest


class SandboxViolation(RuntimeError): ...


_ALLOWED_ROOTS: list[pathlib.Path] = []
_REAL = {
    "rmtree": shutil.rmtree,
    "os_remove": os.remove,
    "os_unlink": os.unlink,
    "os_rmdir": os.rmdir,
    "path_unlink": pathlib.Path.unlink,
    "path_rmdir": pathlib.Path.rmdir,
    "os_chmod": os.chmod,
    "os_fchmod": getattr(os, "fchmod", None),
    "os_rename": os.rename,
    "os_replace": os.replace,
    "path_rename": pathlib.Path.rename,
    "path_replace": pathlib.Path.replace,
    "move": shutil.move,
}


def _proc_fd_path(fd: int) -> str:
    return os.readlink(f"/proc/self/fd/{fd}")


def _fcntl_fd_path(fd: int) -> str:
    import fcntl
    getpath = getattr(fcntl, "F_GETPATH", None)
    if getpath is None:
        raise OSError("no way to resolve a file descriptor to a path here")
    return os.fsdecode(fcntl.fcntl(fd, getpath, bytes(1024)).split(b"\0", 1)[0])


_FD_RESOLVERS = [_proc_fd_path, _fcntl_fd_path]


def _fd_path(fd: int) -> str:
    last: OSError | None = None
    for resolve in _FD_RESOLVERS:
        try:
            return resolve(fd)
        except OSError as exc:
            last = exc
    raise last or OSError("no file-descriptor resolver configured")


def _under_allowed_root(p: pathlib.Path) -> bool:
    return any(p == root or root in p.parents for root in _ALLOWED_ROOTS)


def _is_allowed(target, dir_fd=None, follow: bool = False) -> bool:
    try:
        if isinstance(target, int):
            return _under_allowed_root(pathlib.Path(_fd_path(target)).resolve())
        raw = os.fsdecode(target)
        p = pathlib.Path(raw)
        if dir_fd is not None and not p.is_absolute():
            p = pathlib.Path(_fd_path(dir_fd)) / p
        p = p.absolute()
        seps = tuple(s for s in (os.sep, os.altsep) if s)
        names_a_directory = (raw.endswith(seps)
                             or raw.endswith(tuple(s + "." for s in seps))
                             or p.name in ("", ".", ".."))
        if follow or names_a_directory:
            p = p.resolve()
        else:
            p = p.parent.resolve() / p.name
    except (TypeError, ValueError, OSError):
        return False
    return _under_allowed_root(p)


def _refuse(target, op: str):
    raise SandboxViolation(
        f"test tried to {op} {str(target)!r}, which is outside the test "
        f"sandbox (allowed roots: {[str(r) for r in _ALLOWED_ROOTS]}). "
        "If the code under test was meant to refuse this, its guard is "
        "missing or broken — that is the bug to fix."
    )


def _guarded_rmtree(path, ignore_errors=False, onerror=None, **kw):
    if not _is_allowed(path, kw.get("dir_fd")):
        _refuse(path, "rmtree")
    return _REAL["rmtree"](path, ignore_errors=ignore_errors, onerror=onerror, **kw)


def _guarded_os_remove(path, *a, dir_fd=None, **kw):
    if not _is_allowed(path, dir_fd):
        _refuse(path, "remove")
    return _REAL["os_remove"](path, *a, dir_fd=dir_fd, **kw)


def _guarded_os_unlink(path, *a, dir_fd=None, **kw):
    if not _is_allowed(path, dir_fd):
        _refuse(path, "unlink")
    return _REAL["os_unlink"](path, *a, dir_fd=dir_fd, **kw)


def _guarded_os_rmdir(path, *a, dir_fd=None, **kw):
    if not _is_allowed(path, dir_fd):
        _refuse(path, "rmdir")
    return _REAL["os_rmdir"](path, *a, dir_fd=dir_fd, **kw)


def _guarded_os_chmod(path, mode, *a, dir_fd=None, **kw):
    if not _is_allowed(path, dir_fd, follow=kw.get("follow_symlinks", True)):
        _refuse(path, "chmod")
    return _REAL["os_chmod"](path, mode, *a, dir_fd=dir_fd, **kw)


def _guarded_os_fchmod(fd, mode):
    if not _is_allowed(fd, follow=True):
        _refuse(fd, "fchmod")
    return _REAL["os_fchmod"](fd, mode)


def _guard_move(op: str, src, dst, src_dir_fd=None, dst_dir_fd=None) -> None:
    if not _is_allowed(src, src_dir_fd):
        _refuse(src, op + " (source)")
    if not _is_allowed(dst, dst_dir_fd):
        _refuse(dst, op + " onto (destination)")


def _guarded_os_rename(src, dst, *a, src_dir_fd=None, dst_dir_fd=None, **kw):
    _guard_move("rename", src, dst, src_dir_fd, dst_dir_fd)
    return _REAL["os_rename"](src, dst, *a, src_dir_fd=src_dir_fd,
                              dst_dir_fd=dst_dir_fd, **kw)


def _guarded_os_replace(src, dst, *a, src_dir_fd=None, dst_dir_fd=None, **kw):
    _guard_move("replace", src, dst, src_dir_fd, dst_dir_fd)
    return _REAL["os_replace"](src, dst, *a, src_dir_fd=src_dir_fd,
                               dst_dir_fd=dst_dir_fd, **kw)


def _guarded_path_rename(self, target):
    _guard_move("rename", self, target)
    return _REAL["path_rename"](self, target)


def _guarded_path_replace(self, target):
    _guard_move("replace", self, target)
    return _REAL["path_replace"](self, target)


def _guarded_move(src, dst, *a, **kw):
    _guard_move("move", src, dst)
    return _REAL["move"](src, dst, *a, **kw)


def _guarded_path_unlink(self, missing_ok=False):
    if not _is_allowed(self):
        _refuse(self, "unlink")
    return _REAL["path_unlink"](self, missing_ok=missing_ok)


def _guarded_path_rmdir(self):
    if not _is_allowed(self):
        _refuse(self, "rmdir")
    return _REAL["path_rmdir"](self)


_TEMP_ENV = ("TMPDIR", "TEMP", "TMP")


@pytest.fixture(scope="session", autouse=True)
def _fs_guard(tmp_path_factory):
    _ALLOWED_ROOTS.clear()
    _ALLOWED_ROOTS.append(tmp_path_factory.getbasetemp().resolve())
    session_tmp = tmp_path_factory.mktemp("session-tmp")
    saved_tempdir = tempfile.tempdir
    saved_env = {name: os.environ.get(name) for name in _TEMP_ENV}
    tempfile.tempdir = str(session_tmp)
    for name in _TEMP_ENV:
        os.environ[name] = str(session_tmp)
    shutil.rmtree = _guarded_rmtree
    os.remove = _guarded_os_remove
    os.unlink = _guarded_os_unlink
    os.rmdir = _guarded_os_rmdir
    os.chmod = _guarded_os_chmod
    if _REAL["os_fchmod"] is not None:
        os.fchmod = _guarded_os_fchmod
    os.rename = _guarded_os_rename
    os.replace = _guarded_os_replace
    pathlib.Path.rename = _guarded_path_rename
    pathlib.Path.replace = _guarded_path_replace
    shutil.move = _guarded_move
    pathlib.Path.unlink = _guarded_path_unlink
    pathlib.Path.rmdir = _guarded_path_rmdir
    yield
    shutil.rmtree = _REAL["rmtree"]
    os.remove = _REAL["os_remove"]
    os.unlink = _REAL["os_unlink"]
    os.rmdir = _REAL["os_rmdir"]
    os.chmod = _REAL["os_chmod"]
    if _REAL["os_fchmod"] is not None:
        os.fchmod = _REAL["os_fchmod"]
    os.rename = _REAL["os_rename"]
    os.replace = _REAL["os_replace"]
    pathlib.Path.rename = _REAL["path_rename"]
    pathlib.Path.replace = _REAL["path_replace"]
    shutil.move = _REAL["move"]
    pathlib.Path.unlink = _REAL["path_unlink"]
    pathlib.Path.rmdir = _REAL["path_rmdir"]
    tempfile.tempdir = saved_tempdir
    for name, value in saved_env.items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value


@pytest.fixture
def fs_allow():
    added: list[pathlib.Path] = []

    def allow(root) -> None:
        r = pathlib.Path(root).resolve()
        _ALLOWED_ROOTS.append(r)
        added.append(r)

    yield allow
    for r in added:
        _ALLOWED_ROOTS.remove(r)
