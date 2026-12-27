"""Folders that this process must not change. Only for tests and development tools, see ``tools/isolated.py``.

``CLEANFRAME_KEEP_OUT`` names them, separated like the search path. It is inherited, so it also holds for the worker,
for a second window and for the packaged app. Python itself reports every file it is about to open or change, and the
first attempt inside such a folder raises ``Trespass``. Reading stays possible, because large models are shared on
purpose.

**Where a path really leads.** A path is looked at twice: as it is written, and as the place on disk that it leads to
once every symbolic link and Windows junction in it is followed, for the part that exists. So a link to a protected
folder, a link to a link, a link to a folder above it, a relative path and a file that does not exist yet inside one
are all recognised. Upper and lower case are the same where the system says so.

**What this cannot see.** It is a net under tests, not a wall. docs/DEVELOPMENT.md has the whole list; in short:

* libraries that write without Python (Qt, FFmpeg, PyTorch, SQLite's own files) and other programs. Code that hands
  such a library a path asks ``check`` first, Qt's own files are moved by ``tools/isolated.py``, and a program that is
  started without ``CLEANFRAME_KEEP_OUT`` in its environment is refused;
* a second hard link to a protected file, a Windows share or another name for the same drive (also the
  ``\\\\?\\GLOBALROOT`` and volume forms, which are taken for devices), and anything a file system does behind a path;
* files that were opened before the folders were named.

That is why there is a second check that shares no code with this one: ``tools/isolated.py`` records what is in the
folders, and afterwards says what changed, however it was changed. ``CLEANFRAME_KEEP_OUT_REPORT`` can name a file that
gets a line for every attempt, so that a test also learns about one in another thread or process.
"""

from __future__ import annotations

import os
import sys
import time

VARIABLE, REPORT = "CLEANFRAME_KEEP_OUT", "CLEANFRAME_KEEP_OUT_REPORT"
WRITING = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
# What each report from Python says: which of its values are paths that get changed, and where the folder is that a
# relative one is meant from, if the call can name one. Paths that are only read are left out.
CHANGES: dict[str, tuple[tuple[int, int | None], ...]] = {
    "os.mkdir": ((0, 2),), "os.remove": ((0, 1),), "os.rmdir": ((0, 1),), "os.rename": ((0, 2), (1, 3)),
    "os.link": ((0, 2), (1, 3)), "os.symlink": ((1, 2),), "os.truncate": ((0, None),), "os.chmod": ((0, 2),),
    "os.utime": ((0, 3),), "os.chown": ((0, 3),), "os.chflags": ((0, None),), "os.setxattr": ((0, None),),
    "os.removexattr": ((0, None),), "shutil.rmtree": ((0, 1),), "shutil.move": ((0, None), (1, None)),
    "shutil.copyfile": ((1, None),), "shutil.copymode": ((1, None),), "shutil.copystat": ((1, None),),
    "shutil.copytree": ((1, None),), "shutil.chown": ((0, None),), "shutil.unpack_archive": ((1, None),),
    "shutil.make_archive": ((0, None),), "tempfile.mkstemp": ((0, None),), "tempfile.mkdtemp": ((0, None),),
    "sqlite3.connect": ((0, None),), "_winapi.CopyFile2": ((1, None),), "_winapi.CreateJunction": ((1, None),)}
STARTS = {"subprocess.Popen": 3, "os.exec": 2, "os.posix_spawn": 2, "os.spawn": 3}  # Where the environment is.


class Trespass(BaseException):
    """No ordinary exception, so that nothing that carries on after an error can hide it."""


def _plain(path) -> str:
    """The path as it is written, in one spelling."""
    path = os.fsdecode(path)
    for prefix, instead in (("\\\\?\\UNC\\", "\\\\"), ("\\\\?\\", ""), ("\\\\.\\", "")):
        if os.name == "nt" and path.startswith(prefix) and (instead or path[len(prefix) + 1 : len(prefix) + 2] == ":"):
            path = instead + path[len(prefix) :]
            break
    return os.path.normcase(os.path.abspath(path))


def _physical(path) -> str:
    """Where it leads on disk: links and junctions followed as far as the path exists, the rest as written."""
    try:
        return _plain(os.path.realpath(os.fsdecode(path)))
    except (OSError, ValueError):  # A link in a circle, or a name the system does not take.
        return _plain(path)


def _device(path: str) -> bool:
    """A pipe, a console or another device of Windows, not a file in a folder. Asking where such a path leads would
    open it, and a pipe can be opened only once."""
    if os.name != "nt" or not path.startswith(("\\\\.\\", "\\\\?\\")):
        return False
    rest = path[4:]
    return not (rest[1:2] == ":" or rest[:4].upper() == "UNC\\")


_roots_at: dict[tuple[str, ...], tuple[float, tuple[str, ...]]] = {}


def _roots(folders: tuple[str, ...]) -> tuple[str, ...]:
    """The folders under both of their names. Looked up again after a moment, since a link can be made any time."""
    now = time.monotonic()
    known = _roots_at.get(folders)
    if known is None or now - known[0] > 1.0:
        both = tuple(dict.fromkeys(form for f in folders for form in (_plain(f), _physical(f))))
        _roots_at.clear()
        _roots_at[folders] = known = (now, both)
    return known[1]


def _under(dir_fd) -> str | None:
    """The folder that an open directory is, for calls that name a path from there."""
    if not isinstance(dir_fd, int):
        return None
    for look in (f"/proc/self/fd/{dir_fd}", f"/dev/fd/{dir_fd}"):
        try:
            found = os.readlink(look)
        except OSError:
            continue
        if os.path.isabs(found):
            return found
    try:
        import fcntl

        return os.fsdecode(fcntl.fcntl(dir_fd, fcntl.F_GETPATH, b"\0" * 1024).split(b"\0")[0]) or None
    except (ImportError, AttributeError, OSError):
        return None


def forbidden(path, folders: tuple[str, ...], dir_fd=None) -> bool:
    """``dir_fd``: the open folder that a relative ``path`` is meant from, where a call has one."""
    if path is None or isinstance(path, int):  # A file that is open already.
        return False
    try:
        path = os.fsdecode(path)
        # Python reports "no folder given" as a negative number (-1, or AT_FDCWD), not as nothing.
        if isinstance(dir_fd, int) and dir_fd >= 0 and not os.path.isabs(path):
            base = _under(dir_fd)
            if base is None:  # Nobody can say where that is. See the list of what this cannot see.
                return False
            path = os.path.join(base, path)
        if _device(path):
            return False
        forms = {_plain(path), _physical(path)}
    except (TypeError, ValueError):
        return False
    return any(form == f or form.startswith(f.rstrip(os.sep) + os.sep) for form in forms for f in _roots(folders))


_active: tuple[str, ...] = ()


def _watch(event: str, args: tuple) -> None:
    if event == "open":
        path, _mode, flags = args
        touched = ((path, None),) if isinstance(flags, int) and flags & WRITING else ()
    elif event == "_winapi.CreateFile":  # Access to write, or anything but opening what is there.
        touched = ((args[0], None),) if args[1] & 0x40000000 or args[3] != 3 else ()
    elif event in CHANGES:
        touched = tuple((args[at], args[base] if base is not None and base < len(args) else None)
                        for at, base in CHANGES[event] if at < len(args))
    elif event in STARTS:
        env = args[STARTS[event]] if STARTS[event] < len(args) else None
        if env is not None and not _named(env):
            _refuse(event, "a program without CLEANFRAME_KEEP_OUT in its environment")
        return
    else:
        return
    for path, base in touched:
        if event == "sqlite3.connect" and (not isinstance(path, (str, bytes, os.PathLike)) or path == ":memory:"):
            continue
        if forbidden(path, _active, base):
            if "__pycache__" in os.fsdecode(path):  # Python only wants to be faster, and accepts a no.
                raise PermissionError(f"read only: {path}")
            _refuse(event, path)


def _named(env) -> bool:
    """Whether a program that is started with this environment will keep out as well."""
    try:
        names = {os.fsdecode(k).upper(): v for k, v in dict(env).items()}
    except (TypeError, ValueError):
        return True
    return bool(names.get(VARIABLE))


def _refuse(what: str, path) -> None:
    text = f"{what} on {os.fsdecode(path)}: a test or tool tried to change real data"
    if report := os.environ.get(REPORT):
        with open(report, "a", encoding="utf-8") as f:
            f.write(text + "\n")
    if sys.stderr:
        print(f"cleanframe.guard: {text}", file=sys.stderr, flush=True)
    raise Trespass(text)


def check(path) -> None:
    """Before giving a path to a library that writes the file itself."""
    if forbidden(path, _active):
        _refuse("write", path)


def _open_from(real):
    """``os.open`` with a folder to start from: Python's report of it leaves that folder out."""
    def opened(path, flags, mode=0o777, *, dir_fd=None):
        if dir_fd is not None and flags & WRITING and forbidden(path, _active, dir_fd):
            _refuse("open", os.path.join(_under(dir_fd) or "", os.fsdecode(path)))
        return real(path, flags, mode, dir_fd=dir_fd) if dir_fd is not None else real(path, flags, mode)

    opened.__wrapped__ = real
    return opened


def keep_out(folders: list[str]) -> None:
    """From now on, for this process and everything it starts. Folders can be added but never taken away."""
    global _active
    first = not _active
    _active = tuple(dict.fromkeys([*_active, *(_plain(f) for f in folders if f)]))
    if _active:
        os.environ[VARIABLE] = os.pathsep.join(_active)
        if first:
            sys.addaudithook(_watch)
            if os.open in os.supports_dir_fd:
                os.open = _open_from(os.open)


def active() -> tuple[str, ...]:
    return _active


if os.environ.get(VARIABLE):
    keep_out(os.environ[VARIABLE].split(os.pathsep))
