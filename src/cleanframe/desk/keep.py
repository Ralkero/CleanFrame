"""The queue on disk, so that it is still there after closing, a crash or a power cut. No Qt.

Every window has one file, ``queue/<number>.json``, and each job its own copy of the project beside it,
``queue/<job>.cleanframe``. A window that starts takes over the files of windows that are gone. Two open windows
never share a file, so neither can undo what the other wrote.

A file is replaced as a whole, after the new one has reached the disk, and the one before is kept as ``.bak``. It has a
checksum. Paint is in the project copies; videos and finished pictures are never in here.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import time
import uuid
from pathlib import Path

import psutil

from ..pipeline.store import read_json, replace_file
from .session import _running

log = logging.getLogger(__name__)
FORMAT = 1
OLD = 86400.0  # Seconds after which a project copy that no queue knows is thrown away.


def _sum(tasks: list[dict]) -> str:
    return hashlib.sha256(json.dumps(tasks, sort_keys=True).encode()).hexdigest()[:32]


class Unreadable(Exception):
    pass


class Newer(Exception):
    pass


def _read(file: Path) -> dict:
    data = read_json(file)
    if data and isinstance(data.get("format"), int) and data["format"] > FORMAT:
        raise Newer
    if not data or data.get("format") != FORMAT or not isinstance(data.get("tasks"), list) or \
            data.get("sum") != _sum(data["tasks"]):
        raise Unreadable
    return data


class Keep:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.file = folder / f"{uuid.uuid4().hex[:12]}.json"
        self.failed = ""  # Why the last writing did not work.
        self._me = {"pid": os.getpid(), "started": psutil.Process().create_time()}

    def snapshot(self, task_id: str) -> Path:
        return self.folder / f"{task_id}.cleanframe"

    # -- writing
    def save(self, tasks: list[dict], closed: bool = False) -> bool:
        data = {"format": FORMAT, "owner": self._me, "closed": closed, "changed": time.time(), "sum": _sum(tasks),
                "tasks": tasks}
        partial = self.file.with_suffix(".part")
        try:
            if not tasks and closed:
                for name in (".json", ".bak"):
                    self.file.with_suffix(name).unlink(missing_ok=True)
                return True
            self.folder.mkdir(parents=True, exist_ok=True)
            with partial.open("w", encoding="utf-8") as f:
                json.dump(data, f, indent=1)
                f.flush()
                os.fsync(f.fileno())
            if self.file.exists():
                shutil.copyfile(self.file, self.file.with_suffix(".bak"))
            replace_file(partial, self.file)
        except OSError as exc:
            log.warning("The queue could not be saved", exc_info=True)
            self.failed = exc.strerror or str(exc)
            return False
        self.failed = ""
        return True

    # -- reading
    def load(self) -> tuple[list[dict], list[str]]:
        """The jobs of windows that are gone, in their order, and what to tell about it."""
        tasks, notes, taken = [], [], []
        found = sorted((f for f in self.folder.glob("*.json*") if f.suffix != ".bak" and ".damaged" not in f.name),
                       key=lambda f: f.stat().st_mtime) if self.folder.is_dir() else []
        for file in found:
            stem = file.name.split(".json")[0]
            try:
                try:
                    data = _read(file)
                except Unreadable:
                    data = _read(self.folder / f"{stem}.bak")
                    notes.append("The list of jobs was damaged, so the version before its last change was used.")
            except Newer:
                notes.append("A newer version of CleanFrame left jobs in the queue. They are only shown there.")
                continue
            except Unreadable:
                self._set_aside(file)
                notes.append("The list of jobs from the last time is damaged and could not be read. Finished results "
                             "are not affected.")
                continue
            owner = data.get("owner") or {}
            if not data.get("closed") and _running(owner.get("pid"), owner.get("started")):
                continue
            mine = file.with_name(f"{stem}.json-{self.file.stem}")
            try:
                os.rename(file, mine)  # Whoever manages this first has it.
            except OSError:
                continue
            taken += [mine, self.folder / f"{stem}.bak"]
            known = {t.get("id") for t in tasks}
            for t in data["tasks"]:
                if isinstance(t, dict) and t.get("id") and t["id"] not in known:
                    tasks.append({**t, "crashed": not data.get("closed")})
        if tasks and not self.save(tasks):  # Without a new file, the old ones have to stay.
            for file in taken:
                if ".json-" in file.name:
                    os.rename(file, file.with_name(file.name.split("-")[0]))
            return tasks, notes
        for file in taken:
            file.unlink(missing_ok=True)
        self._tidy()
        return tasks, list(dict.fromkeys(notes))

    def _set_aside(self, file: Path) -> None:
        try:
            replace_file(file, file.with_name(f"{file.name.split('.json')[0]}.damaged-{int(time.time())}.txt"))
        except OSError:
            log.warning("A damaged queue could not be set aside", exc_info=True)

    def _tidy(self) -> None:
        """Project copies that no queue mentions. A file that cannot be read may mention them, so then all stay."""
        known = set()
        for file in self.folder.glob("*.json*"):
            data = read_json(file)
            if data is None:
                return
            known |= {t.get("id") for t in data.get("tasks", []) if isinstance(t, dict)}
        if any(self.folder.glob("*.damaged-*")):
            return
        for file in [*self.folder.glob("*.cleanframe"), *self.folder.glob("*.part")]:
            try:
                if file.name.split(".")[0] not in known and file.stat().st_mtime < time.time() - OLD:
                    file.unlink()
            except OSError:
                pass
