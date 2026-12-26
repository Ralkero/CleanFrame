"""Folders that this process must not change. Only for tests and development tools, see ``tools/isolated.py``.

``CLEANFRAME_KEEP_OUT`` names them, separated like the search path. It is inherited, so it also holds for the worker,
for a second window and for the packaged app. Python itself reports every file it is about to open or change, and the
first attempt inside such a folder raises ``Trespass``. Reading stays possible, because large models are shared on
purpose.

Libraries that write without Python are not seen, so code that hands them a path asks ``check`` first. Qt's own files
are moved by ``tools/isolated.py`` instead. ``CLEANFRAME_KEEP_OUT_REPORT`` can name a file that gets a line for every
attempt, so that a test also learns about one in another thread or process.
"""

from __future__ import annotations

import os
import sys

VARIABLE, REPORT = "CLEANFRAME_KEEP_OUT", "CLEANFRAME_KEEP_OUT_REPORT"
WRITING = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
CHANGES = {"os.mkdir": 1, "os.remove": 1, "os.rmdir": 1, "os.rename": 2, "os.link": 2, "os.symlink": 2,
           "os.truncate": 1, "os.chmod": 1, "os.utime": 1, "shutil.rmtree": 1, "shutil.move": 2}


class Trespass(BaseException):
    """No ordinary exception, so that nothing that carries on after an error can hide it."""


def _plain(path) -> str:
    return os.path.normcase(os.path.abspath(os.fsdecode(path)))


def forbidden(path, folders: tuple[str, ...]) -> bool:
    if path is None or isinstance(path, int):  # A file that is open already.
        return False
    try:
        path = _plain(path)
    except (TypeError, ValueError):
        return False
    return any(path == f or path.startswith(f + os.sep) for f in folders)


_active: tuple[str, ...] = ()


def _watch(event: str, args: tuple) -> None:
    if event == "open":
        path, _mode, flags = args
        touched = (path,) if isinstance(flags, int) and flags & WRITING else ()
    elif event == "_winapi.CopyFile2":  # What copying is on Windows. The original is only read.
        touched = args[1:2]
    elif event in CHANGES:
        touched = args[: CHANGES[event]]
    else:
        return
    for path in touched:
        if forbidden(path, _active):
            if "__pycache__" in os.fsdecode(path):  # Python only wants to be faster, and accepts a no.
                raise PermissionError(f"read only: {path}")
            _refuse(event, path)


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


def keep_out(folders: list[str]) -> None:
    """From now on, for this process and everything it starts. Folders can be added but never taken away."""
    global _active
    first = not _active
    _active = tuple(dict.fromkeys([*_active, *(_plain(f) for f in folders if f)]))
    if _active:
        os.environ[VARIABLE] = os.pathsep.join(_active)
        if first:
            sys.addaudithook(_watch)


def active() -> tuple[str, ...]:
    return _active


if os.environ.get(VARIABLE):
    keep_out(os.environ[VARIABLE].split(os.pathsep))
