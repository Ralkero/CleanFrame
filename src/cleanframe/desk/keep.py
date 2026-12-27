"""The queue on disk, so that it is still there after closing, a crash or a power cut. No Qt.

Every window has one file, ``queue/<number>.json``, and each job its own copy of the project beside it,
``queue/<job>.cleanframe``. A window that starts takes over the files of windows that are gone. Two open windows
never share a file, so neither can undo what the other wrote.

A file is replaced as a whole, after the new one has reached the disk, and the one before is kept as ``.bak``. It has a
checksum. Paint is in the project copies; videos and finished pictures are never in here.

**Whose a list is.** Beside each list is ``<number>.lock``, which its window holds locked for as long as its process
lives (lock.py). To take over a list, a window has to get that lock; only one can. With the lock it reads the list,
writes the jobs into its own, and only then removes the old one. It lets go of the lock when the old list is gone, or
when its own process ends. So at every moment a job is in at least one list on disk, and a list is in one window's
hands. A window that dies half-way leaves both lists; the next one takes both and counts each job once.

Taking over is done by one window at a time (``taking-over.gate``, held for the moment it takes). Whoever has the
gate takes every list that is free, so the two lists a dead window may have left of the same jobs are always found
together. A window that cannot get the gate within a few seconds starts without taking anything over; the jobs are then
in another window's hands or wait for the next one.

Nothing is renamed to take a list, and no process number is trusted for a list that says it uses locks: a number can
be given out again, a lock cannot. Lists of versions before 0.4.0-preview.3 have no lock, so for those the process
number and its starting time are looked at, as those versions did.
"""

from __future__ import annotations

import contextlib
import errno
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
from .lock import FileLock
from .session import _running

log = logging.getLogger(__name__)
FORMAT = 1
OLD = 86400.0  # Seconds after which a project copy that no queue knows is thrown away.
GATE = "taking-over.gate"
WAIT = 3.0  # Seconds to wait for another window that is taking over.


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


class _Claim:
    """A list of a window that is gone, in this window's hands until its jobs are safely in this window's own."""

    def __init__(self, lock: FileLock, files: list[Path]) -> None:
        self.lock, self.files = lock, files


class Keep:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.file = folder / f"{uuid.uuid4().hex[:12]}.json"
        self.failed = ""  # Why the last writing did not work.
        self.ever = False  # Whether anything was written since this window started.
        self._me = {"pid": os.getpid(), "started": psutil.Process().create_time()}
        self._lock = FileLock(self.file.with_suffix(".lock"))
        self._claims: list[_Claim] = []

    def _at(self, point: str) -> None:
        """Tests stop or end the process at named points of taking over."""

    def snapshot(self, task_id: str) -> Path:
        return self.folder / f"{task_id}.cleanframe"

    # -- writing
    def save(self, tasks: list[dict], closed: bool = False) -> bool:
        data = {"format": FORMAT, "owner": self._me, "locks": True, "closed": closed, "changed": time.time(),
                "sum": _sum(tasks), "tasks": tasks}
        partial = self.file.with_suffix(".part")
        try:
            if not tasks and closed:
                for name in (".json", ".bak"):
                    self.file.with_suffix(name).unlink(missing_ok=True)
                self._settle()
                self._lock.release(remove=True)
                return True
            self.folder.mkdir(parents=True, exist_ok=True)
            if not self._lock.acquire():  # Nobody else knows this name, so this means the folder is in trouble.
                raise OSError(errno.EACCES, "The queue's lock could not be taken")
            with partial.open("w", encoding="utf-8") as f:
                json.dump(data, f, indent=1)
                f.flush()
                os.fsync(f.fileno())
            if self.file.exists():
                # The backup is replaced as a whole as well: one that is cut short would be no backup.
                before = self.file.with_suffix(".bak-part")
                shutil.copyfile(self.file, before)
                replace_file(before, self.file.with_suffix(".bak"))
            replace_file(partial, self.file)
        except OSError as exc:
            log.warning("The queue could not be saved in %s", self.folder, exc_info=True)
            self.failed = exc.strerror or str(exc)
            for left in (partial, self.file.with_suffix(".bak-part")):
                with contextlib.suppress(OSError):
                    left.unlink(missing_ok=True)
            return False
        self.failed, self.ever = "", True
        self._at("saved")
        self._settle()  # Whatever was taken over is in this window's list now, on disk.
        return True

    def release(self) -> None:
        """The window closes. Its list, if one is left, is for whoever comes next."""
        for claim in self._claims:  # Never written into this window's list: they stay where they are.
            claim.lock.release()
        self._claims = []
        self._lock.release()

    def _settle(self) -> None:
        """Remove the lists that were taken over. Until one is really gone, its lock stays in this window's hands."""
        left = []
        for claim in self._claims:
            try:
                for file in claim.files:
                    file.unlink(missing_ok=True)
            except OSError:
                log.warning("A queue that was taken over could not be removed", exc_info=True)
                left.append(claim)
                continue
            claim.lock.release(remove=True)
        if self._claims and not left:
            self._at("cleaned")
        self._claims = left

    # -- reading
    def load(self) -> tuple[list[dict], list[str]]:
        """The jobs of windows that are gone, in their order, and what to tell about it."""
        if not self.folder.is_dir():
            return [], []
        gate, patience = FileLock(self.folder / GATE), time.monotonic() + WAIT
        try:
            while not gate.acquire():
                if time.monotonic() > patience:
                    log.warning("Another window has been taking over the queue for %s s; nothing was taken", WAIT)
                    return [], []
                time.sleep(0.02)
        except OSError:
            log.warning("The queue's folder cannot be written to, so nothing was taken over", exc_info=True)
            self.failed = "The folder of the queue cannot be written to"
            return [], []
        try:
            return self._take_over()
        finally:
            gate.release()

    def _take_over(self) -> tuple[list[dict], list[str]]:
        tasks, notes = [], []
        try:
            found = sorted((f for f in self.folder.glob("*.json*") if f.suffix != ".bak" and ".damaged" not in f.name
                            and f != self.file), key=lambda f: f.stat().st_mtime) if self.folder.is_dir() else []
        except OSError:  # One of them went away while they were listed: another window is taking over as well.
            found = [f for f in self.folder.glob("*.json*") if f.suffix != ".bak" and ".damaged" not in f.name
                     and f != self.file]
        for file in found:
            stem = file.name.split(".json")[0]
            lock = FileLock(self.folder / f"{stem}.lock")
            try:
                if not lock.acquire():
                    continue  # Its window is open, or another one is taking it over at this moment.
            except OSError:
                log.warning("A queue could not be looked at", exc_info=True)
                continue
            self._at("claiming")
            keep = False
            try:
                if not file.exists():  # Somebody took it over between the listing and the lock.
                    lock.release(remove=not (self.folder / f"{stem}.json").exists())
                    continue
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
                    notes.append("The list of jobs from the last time is damaged and could not be read. Finished "
                                 "results are not affected.")
                    continue
                owner = data.get("owner") or {}
                if not data.get("locks") and not data.get("closed") and _running(owner.get("pid"),
                                                                                  owner.get("started")):
                    continue  # A window of an earlier version, which holds no lock.
                keep = True
                self._claims.append(_Claim(lock, [file, self.folder / f"{stem}.bak"]))
                known = {t.get("id") for t in tasks}
                for t in data["tasks"]:
                    if isinstance(t, dict) and t.get("id") and t["id"] not in known:
                        tasks.append({**t, "crashed": not data.get("closed")})
            finally:
                if not keep:
                    lock.release()
        self._at("claimed")
        if tasks:
            self.save(tasks)  # If this does not work, the old lists stay, in this window's hands. See ``_settle``.
        else:
            self._settle()
        if not self.failed:
            self._tidy()
        return tasks, list(dict.fromkeys(notes))

    def _set_aside(self, file: Path) -> None:
        try:
            replace_file(file, file.with_name(f"{file.name.split('.json')[0]}.damaged-{int(time.time())}.txt"))
        except OSError:
            log.warning("A damaged queue could not be set aside", exc_info=True)

    def _tidy(self) -> None:
        """Project copies that no queue mentions, and locks of lists that are gone. A list that cannot be read may
        mention copies, so then all stay. What only the backup of a list mentions stays too."""
        known, lists = set(), set()
        for file in self.folder.glob("*.json*"):
            stem = file.name.split(".json")[0]
            lists.add(stem)
            data, before = read_json(file), read_json(self.folder / f"{stem}.bak")
            if data is None and before is None:
                return
            for each in (data, before):
                known |= {t.get("id") for t in (each or {}).get("tasks", []) if isinstance(t, dict)}
        if any(self.folder.glob("*.damaged-*")):
            return
        for file in self.folder.glob("*.bak"):  # A backup whose list is gone, perhaps not for good.
            if file.stem not in lists:
                data = read_json(file)
                if data is None:
                    return
                known |= {t.get("id") for t in data.get("tasks", []) if isinstance(t, dict)}
        for file in [*self.folder.glob("*.cleanframe"), *self.folder.glob("*.part")]:
            try:
                if file.name.split(".")[0] not in known and file.stat().st_mtime < time.time() - OLD:
                    file.unlink()
            except OSError:
                pass
        for file in self.folder.glob("*.lock"):
            if file.stem not in lists and file != self._lock.path:
                lock = FileLock(file)
                with contextlib.suppress(OSError):
                    if lock.acquire():  # Nobody is about to write a list of that name.
                        lock.release(remove=not (self.folder / f"{file.stem}.json").exists())
