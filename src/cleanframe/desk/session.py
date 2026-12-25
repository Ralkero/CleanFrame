"""Recovery copies of open work. Finished results live in the results folder; this keeps the paint that belongs to
them, so nothing is lost by a crash or by closing without choosing a file name."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path

import psutil

from .. import paths
from ..pipeline.store import read_json, write_json


@dataclass(frozen=True)
class Recoverable:
    file: Path
    video: str
    saved_as: str
    changed: float
    crashed: bool


class Session:
    """The open project's recovery copy."""

    def __init__(self, project_id: str, video: str, saved_as: Path | None) -> None:
        self.file = paths.sessions_dir() / f"{project_id}.cleanframe"
        self.note = self.file.with_suffix(".json")
        self.video = video
        self._write(saved_as, open_now=True)

    def _write(self, saved_as: Path | None, open_now: bool) -> None:
        self.saved_as = saved_as
        me = psutil.Process()
        write_json(self.note, {"video": self.video, "saved_as": str(saved_as or ""), "open": open_now,
                               "pid": os.getpid(), "started": me.create_time(), "changed": time.time()})

    def saved(self, path: Path) -> None:
        """Everything is in the user's own file now."""
        self.file.unlink(missing_ok=True)
        self._write(path, open_now=True)

    def close(self) -> None:
        if self.file.exists():
            self._write(self.saved_as, open_now=False)
        else:
            self.note.unlink(missing_ok=True)


def recoverable() -> list[Recoverable]:
    """Work that was not saved, newest first, leaving out what another window has open."""
    out = []
    for note in paths.sessions_dir().glob("*.json"):
        data, file = read_json(note), note.with_suffix(".cleanframe")
        if not data or not file.exists():
            continue
        if data.get("open") and _running(data.get("pid"), data.get("started")):
            continue
        out.append(Recoverable(file, data.get("video", ""), data.get("saved_as", ""), file.stat().st_mtime,
                               bool(data.get("open"))))
    return sorted(out, key=lambda r: -r.changed)


def _running(pid: int, started: float) -> bool:
    try:
        return abs(psutil.Process(pid).create_time() - started) < 1
    except (psutil.Error, TypeError):
        return False


def saved_as_of(file: Path) -> Path | None:
    name = (read_json(file.with_suffix(".json")) or {}).get("saved_as")
    return Path(name) if name else None
