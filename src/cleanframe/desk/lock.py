"""A lock between processes that the system takes back when its process ends, however it ends. No Qt.

It is a file that is held open with an exclusive lock on it. Nobody has to tidy up after a crash, a process number
that is given out again does not matter, and it holds between two windows of one process as well.
"""

from __future__ import annotations

import contextlib
import os
import sys
from pathlib import Path


class FileLock:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._file = None

    @property
    def held(self) -> bool:
        return self._file is not None

    def acquire(self) -> bool:
        """True if it is ours now. False if somebody else has it. ``OSError`` if the file cannot be made at all."""
        if self._file is not None:
            return True
        for _ in range(3):
            file = self.path.open("a+b")
            try:
                if not _lock(file):
                    file.close()
                    return False
                # Somebody may have removed the file between opening and locking it. Then this is a lock on nothing.
                if _same(file, self.path):
                    self._file = file
                    return True
            except BaseException:
                file.close()
                raise
            file.close()
        return False

    def release(self, remove: bool = False) -> None:
        """``remove``: the file is not needed any more. Only when what it protects is gone as well."""
        file, self._file = self._file, None
        if file is None:
            return
        if remove and os.name != "nt":  # Where an open file can be removed, do it while it is still held.
            with contextlib.suppress(OSError):
                self.path.unlink()
        with contextlib.suppress(OSError):
            file.close()
        if remove and os.name == "nt":
            with contextlib.suppress(OSError):  # Somebody who is just looking has it open. They remove it then.
                self.path.unlink()


def _same(file, path: Path) -> bool:
    if os.name == "nt":  # An open file cannot be removed there.
        return True
    try:
        mine, there = os.fstat(file.fileno()), os.stat(path)
    except OSError:
        return False
    return (mine.st_dev, mine.st_ino) == (there.st_dev, there.st_ino)


if sys.platform == "win32":
    import msvcrt

    def _lock(file) -> bool:
        try:
            file.seek(0)
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True
else:
    import fcntl

    def _lock(file) -> bool:
        try:
            fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        return True
