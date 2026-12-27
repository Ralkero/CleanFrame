"""Work waiting for the AI engine: one task at a time, each with its own copy of the project.

A copy means that the user can go on painting while something runs or waits. If an area changes after it was queued, the
task is marked as outdated: it still makes what it was asked for, which stays valid for undo, and says that it is not
what is on screen. ``refresh`` gives a waiting task the present state instead, and ``renew`` makes a second one with it.

The list is kept on disk, see keep.py. What a window finds there when it starts waits until the user says so, and what
was running when the last one ended is *interrupted*, never done. Going on with it uses all pictures that were finished.
Only a video file that was being written has to be written again from its start.

**When a job is safe on disk.** A job that is not done can go on after a restart only if two things are in the folder
of the queue: the list that names it, and the copy of the project it was queued with. ``Queue.persistence`` is the one
place that says whether that is so, and it says "saved" only if the list was written *and* every such job's copy is
there, in the size the list gives. Each copy is compared with its checksum when it is written, when a job starts, when
the window is about to close and when the next window reads the list; in between only its size is looked at, so that
saving stays quick. A job whose copy could only be made in a temporary folder is *loose*: it runs, it is named as not
saved, and every saving tries again to put its copy where it belongs, the very bytes that were queued.

Before a task starts, its video and its target are looked at. If something is wrong, the task is put aside with an
explanation and the next one starts.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import re
import time
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from ..errors import CleanFrameError
from ..masks import MaskDocument
from ..project import Project
from . import targets
from .engine import Engine
from .keep import Keep, digest, name_of, wrong

log = logging.getLogger(__name__)
WAITING, RUNNING, PAUSED, STOPPING = "waiting", "running", "paused", "stopping"
DONE, FAILED, STOPPED, INTERRUPTED = "done", "failed", "stopped", "interrupted"
AGAIN = (FAILED, STOPPED, INTERRUPTED)  # Can be tried again, or continued.
OVER = (DONE, *AGAIN)
RETRY = 20_000  # Milliseconds between attempts to write a list that could not be written.
#: Why a waiting task does not start by itself: it came from the last time, the user paused it, or something is wrong.
RESTORED, HELD, TROUBLE = "restored", "paused", "trouble"
HISTORY = 60  # How many finished tasks are remembered.
# Why a job's copy of the project is not with the list, for people. Other reasons are what the system said.
GONE = "Its copy of the project is no longer in the folder of the queue"
CHANGED = "Its copy of the project in the folder of the queue is not the one it was queued with"
NEVER = "Its copy of the project could not be kept with the queue"
UNKEPT = "The copy of the project could not be kept with the queue before CleanFrame closed"

KINDS = {"preview": "Preview", "frame": "Frame check", "again": "Render again", "rest": "Clean the whole video",
         "export": "Export"}


class Pace:
    """How long the rest takes, from how fast the last part went. Pauses do not count.

    A standstill, such as loading a model, says nothing about the speed. So only what came after the last one counts,
    and of that the latest third of the time worked, but at least 40 seconds and never more than two minutes."""

    SHARE, SHORTEST, LONGEST = 1 / 3, 40.0, 120.0  # Of the time worked, and seconds.
    LEAST = 20.0  # Seconds of steady work before anything is said. Shorter jobs do not need it.
    STILL = 15.0  # Seconds without progress are a standstill, unless every step takes that long.

    def __init__(self) -> None:
        self._seen: deque[tuple[float, float]] = deque()
        self._gaps: deque[float] = deque(maxlen=60)
        self._shown: tuple[float, float] | None = None

    def add(self, worked: float, fraction: float) -> None:
        if self._seen:
            if fraction <= self._seen[-1][1]:
                return
            gap = worked - self._seen[-1][0]
            if gap > self._standstill():
                self._seen.clear()
            self._gaps.append(gap)
        self._seen.append((worked, fraction))
        while len(self._seen) > 2 and worked - self._seen[1][0] > self.LONGEST:
            self._seen.popleft()

    def _standstill(self) -> float:
        return max(self.STILL, 4 * sorted(self._gaps)[len(self._gaps) // 2]) if self._gaps else self.STILL

    def left(self, worked: float) -> float | None:
        """Seconds, or None while there is not enough to go by."""
        steady = len(self._seen) >= 4 and self._seen[-1][0] - self._seen[0][0] >= self.LEAST
        if not steady:
            if not self._shown:
                return None
            t, before = self._shown  # Standing still or just going on: what was said, less the time since.
            return max(0.0, before - (worked - t))
        since = worked - max(self.SHORTEST, worked * self.SHARE)
        t0, f0 = next((x for x in reversed(self._seen) if x[0] <= since), self._seen[0])
        f1 = self._seen[-1][1]
        if f1 <= f0:  # Nothing moved in that time, so look further back.
            t0, f0 = self._seen[-2]
        # Up to now rather than to the last message, so that a slow step raises the estimate while it lasts.
        now = (1 - f1) * (worked - t0) / (f1 - f0)
        if self._shown:  # Follow slowly, or the number jumps around. But get rid of a wrong one quickly.
            t, before = self._shown
            expected = max(0.0, before - (worked - t))
            share = min(1.0, (worked - t) / (10 if now > expected * 0.6 else 3))
            now = expected + (now - expected) * share
        self._shown = worked, now
        return now


@dataclass
class Task:
    kind: str
    title: str
    project_id: str
    video: str
    file: Path | None = None  # The copy of the project.
    # What that copy is: the name it has in the folder of the queue, its size and its checksum. See keep.py.
    snapshot: dict = field(default_factory=dict)
    loose: str = ""  # Why the copy is not in the folder of the queue, if it is not. The job is not safe on disk then.
    lost: bool = False  # The copy is gone for good and the job has said so. Nothing more can be lost, or tried again.
    looks: dict[str, str] = field(default_factory=dict)  # What each area was like when it was queued.
    # What its copy of the project makes of this job, as far as it decides what comes out: see ``basis_of``. Empty
    # if that is not known, and then the job is the same as no other.
    basis: str = ""
    areas: list[str] | None = None  # Ids, or None for all.
    names: list[str] = field(default_factory=list)
    engines: list[str] = field(default_factory=list)
    ranges: list[tuple[int, int]] = field(default_factory=list)
    force: bool = False
    target: str = ""
    clean: bool = True
    replace: bool = False  # Whether the user agreed to replace a file that already has the name.
    only: list | None = None  # With ``force``: repeat just the runs from and to these frames.
    # An export that was given a number because another job has its name: the name and the leave to replace that
    # were asked for. Empty for every other job, and once the job is sent somewhere else.
    asked: dict = field(default_factory=dict)
    recover: bool = False  # An export may leave out frames that cannot be read. Chosen for this one job only.
    details: dict = field(default_factory=dict)  # More about a failure, as the worker sent it.
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    state: str = WAITING
    stage: str = ""
    overall: float = 0.0
    about: dict = field(default_factory=dict)  # The newest progress message.
    note: str = ""
    busy: dict = field(default_factory=dict)  # Area to the frames being made.
    reply: dict = field(default_factory=dict)
    error: str = ""
    hint: str = ""
    edited: list[str] = field(default_factory=list)  # Names of areas that are not as they were when it was queued.
    outdated: str = ""  # Why the result is not what the project has now.
    began: float = 0.0
    ended: float = 0.0
    rested: float = 0.0  # Seconds spent paused.
    pace: Pace = field(default_factory=Pace)
    source: dict = field(default_factory=dict)  # Which video, see ``MediaInfo.identity``.
    project_file: str = ""  # Where the user saved the project, if so.
    settings: dict = field(default_factory=dict)  # How an export is encoded, only to show it.
    need: int = 0  # Bytes an export will take, roughly.
    hold: str = ""  # Why it waits although it could start.
    trouble: str = ""  # What is wrong, if that is why, and ``fault`` is its kind: missing, changed or target.
    fault: str = ""
    phase: str = ""  # What was going on last: "ai" or "file".
    partial: str = ""  # The unfinished file of an export.
    # An export that is complete and checked and has not got its name: ``file`` where it is, ``expect`` its size and
    # a checksum of its ends, ``result`` what the export reports, and ``summary`` and ``diagnostics`` once the engine
    # has said that naming it failed. CleanFrame removes such a file only once the same video has its name (as a
    # second name of that file, or after a copy that was compared with it). Saving it makes nothing again.
    finished: dict = field(default_factory=dict)
    created: float = field(default_factory=time.time)
    updated: float = field(default_factory=time.time)
    took: float = 0.0  # Seconds worked, once it is over.
    codec: str = ""  # Of the video, to know how long its kind takes.
    batch: str = ""  # Tasks that were added together have the same one.

    def worked(self, now: float | None = None) -> float:
        if not self.began:
            return self.took
        return max(0.0, (self.ended or now or time.monotonic()) - self.began - self.rested)

    @property
    def quick(self) -> bool:
        return self.kind == "frame"


PASSING = {"about", "busy", "pace", "began", "ended", "rested", "stage", "file", "overall"}  # Not worth keeping.


def to_data(task: Task) -> dict:
    out = {f.name: getattr(task, f.name) for f in fields(Task) if f.name not in PASSING}
    out["took"] = round(task.worked(), 1)
    out["overall"] = round(task.overall, 4)
    if "summary" in task.reply:
        out["reply"] = {**task.reply,
                        "summary": {k: v for k, v in (task.reply["summary"] or {}).items() if k != "log"}}
    return out


def from_data(data: dict, folder: Path) -> Task:
    """Raises if it makes no sense."""
    known = {f.name for f in fields(Task)} - PASSING | {"overall"}
    task = Task(**{k: v for k, v in data.items() if k in known})
    task.ranges = [(int(a), int(b)) for a, b in task.ranges]
    if task.state not in (WAITING, RUNNING, PAUSED, STOPPING, *OVER) or task.kind not in KINDS or \
            not re.fullmatch(r"[0-9a-f]{4,32}", task.id) or not isinstance(task.source, dict) or \
            not isinstance(task.snapshot, dict) or not isinstance(task.loose, str) or \
            not isinstance(task.finished, dict) or not isinstance(task.asked, dict):
        raise ValueError(f"{task.kind} {task.state}")
    task.file = folder / name_of(task.id, task.snapshot)
    if task.state in (RUNNING, PAUSED, STOPPING):  # Its window ended without a word.
        task.state = INTERRUPTED
        task.error = "CleanFrame ended while this was running."
    if task.state == INTERRUPTED:
        task.hint = ("The pictures that were finished are used again. The video file has to be written from its start."
                     if task.phase == "file" else "Going on uses everything that was finished.")
        # First of all, and whatever has become of the job's copy of the project: a video that was finished is
        # either under its name by now (then the job is done) or kept (then it waits for a name).
        _left_over(task)
        task.partial = ""
    if task.state != DONE and not task.lost and (why := _unusable(task)):
        kept = Path(task.finished.get("file") or "-")
        if task.state == FAILED and kept.is_file():
            # Its video is finished and only waits for a name. That needs no copy of the project.
            task.hint = f"{task.hint} ({why.removesuffix(', so it cannot go on.')}; saving the video needs none.)"
        else:
            task.state, task.hold, task.lost = FAILED, "", True
            task.error, task.hint = why, "Take it off the list."
    task.loose = ""  # Whatever is used from here on is in the folder of the queue.
    if not isinstance(task.basis, str) or not re.fullmatch(r"[0-9a-f]{32}", task.basis):
        task.basis = ""
    if not task.basis and task.state != DONE and not task.lost:
        # A list from before jobs said what they are (0.4.0-preview.3 and earlier). Its copy of the project says
        # it; if that cannot be read, the job stays one that is the same as no other.
        try:
            task.basis = basis_of(task, Project.load(task.file))
        except Exception:
            log.warning("What the job %s is could not be worked out from its copy of the project", task.id,
                        exc_info=True)
    if task.state == WAITING and not task.hold:
        task.hold = RESTORED
    if task.finished and not Path(task.finished.get("file", "")).is_file() and task.state != DONE:
        task.finished = {}  # It is not there any more, so there is nothing to save; the export is made again.
    return task


def _left_over(task: Task) -> None:
    """An export was being written when its window ended. A file that was still being written is of no use and
    is removed. One that was complete and checked is another matter: it is the finished video, and it is kept,
    or it turns out that it had got its name already."""
    partial = Path(task.partial) if task.partial else None
    if not task.finished.get("file"):
        if partial and ".exporting-" in partial.name:  # Only what this job itself began, and never finished.
            partial.unlink(missing_ok=True)
        return
    _became(task, "CleanFrame ended")


def _became(task: Task, ended: str) -> str:
    """A job ended without saying what became of a video that it had finished and checked (``task.finished``): the
    window closed, the engine stopped, or the job was stopped at that moment. Look: "done" if the video has its name
    (the job is then a finished one), "kept" if it is still there and waits for a name (a failed one that can be
    saved), nothing if it is gone. The one place that decides this."""
    from ..pipeline import integrity

    done = task.finished
    kept, result = Path(done["file"]), dict(done.get("result") or {})
    placed = _placed(kept, Path(task.target), done.get("expect") or {}) if task.target else None
    if placed:  # It was saved, and what ran it could not say so any more.
        with contextlib.suppress(OSError):
            if kept.is_file() and os.path.samefile(kept, placed):
                kept.unlink()  # A second name of the same file, left over from naming it.
        if isinstance(result.get("integrity"), dict):  # The record of the checks, with what is known now.
            result["integrity"] = integrity.published(result["integrity"], placed.name, Path(task.target).name)
        task.state, task.error, task.hint, task.overall, task.details = DONE, "", "", 1.0, {}
        task.reply = {**result, "path": str(placed), "notes": [
            *(result.get("notes") or []), f"{ended} right after this video was saved, so its report has only what "
                                          "the export itself checked."],
            "summary": done.get("summary"), "diagnostics": done.get("diagnostics")}
        task.finished = {}
        return "done"
    if kept.is_file():
        task.state, task.hold = FAILED, ""
        task.error = f"The video is finished, but {ended} before it was saved as “{Path(task.target).name}”."
        task.hint = (f"It is complete and was kept in the same folder as “{kept.name}”. Try again to save it, or "
                     "save it elsewhere. Nothing has to be reconstructed or encoded again.")
        task.details = {"kept": str(kept), "target": task.target, "publication": True, "reason": ended}
        if isinstance(result.get("integrity"), dict):  # Its checks stand; that it has no name is one more.
            result["integrity"] = integrity.unpublished(result["integrity"], kept.name, ended)
            task.finished = {**done, "result": result}
        return "kept"
    task.finished = {}
    return ""


def _placed(kept: Path, target: Path, expect: dict) -> Path | None:
    """Where the finished video was saved, if it was: under the name it was to get, or that name with a number.
    It is known by its size and a checksum of its ends, or by being the same file as the one that was kept."""
    from ..pipeline.export import sample

    for n in range(1, 30):
        name = target if n == 1 else target.with_name(f"{target.stem} ({n}){target.suffix}")
        try:
            if not name.is_file():
                if n > 1:
                    break
                continue
            if (kept.is_file() and os.path.samefile(kept, name)) or (
                    expect and not kept.is_file() and sample(name) == expect):
                return name
        except OSError:
            continue
    return None


def _unusable(task: Task) -> str:
    """Why a job from an earlier window cannot go on, or nothing. Its copy of the project has to be the one it was
    queued with: there, whole, and with the checksum the list wrote down."""
    if task.snapshot.get("sum") and not task.snapshot.get("name"):  # The copy never reached this folder.
        return f"{UNKEPT} ({(task.loose or NEVER).rstrip('.')}), so it cannot go on."
    if task.snapshot.get("sum"):
        why = wrong(task.file, task.snapshot)
        return "" if not why else "Its copy of the project is gone, so it cannot go on." if why == "gone" else \
            f"{CHANGED}, so it cannot go on."
    # A list of a version before 0.4.0-preview.4, which wrote nothing down about the copy. It has to be a project,
    # and the project of this job; what it is then is written down from now on.
    if not task.file.is_file():
        return "Its copy of the project is gone, so it cannot go on."
    try:
        data = task.file.read_bytes()
        if Project.load(task.file).id != task.project_id:
            return f"{CHANGED}, so it cannot go on."
    except (OSError, CleanFrameError):
        return "Its copy of the project cannot be read, so it cannot go on."
    task.snapshot = {"name": task.file.name, "sum": digest(data), "size": len(data)}
    return ""


IDENTITY = 2  # Raised whenever what goes into ``basis_of`` or ``identity`` changes: older ones are then unknown.


def _sum(what) -> str:
    return hashlib.sha256(json.dumps(what, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:32]


def basis_of(task: Task, project: Project) -> str:
    """Everything in the project that decides what this job makes: the paint and the protection of every area that
    is in use, in their order, how and when each is repaired, whether it is locked, which of them the job works on,
    the settings for reconstructing (which engine and device, and what happens to frames that cannot be read), and
    for an export how it is encoded. Values that were never set count as what they stand for, so leaving a setting
    alone and choosing its usual value are the same.

    Every area, not only the job's own: what is removed next to an area is part of what the engine is given for it
    (``reconstruct``: the neighbours' holes), and a lock decides which finished results an area may use. So a job
    for one area is another job once an area beside it is painted, and this errs on that side for areas that are
    far apart: a second job is added where one might have done. Names, colours, hidden paint, markers and the like
    are not in it."""
    doc = project.document
    cleans = task.kind != "export" or task.clean
    # ``project.settings_of``: what the job's copy of the project will say once the engine has loaded it.
    areas = [[x.fingerprint(), asdict(project.settings_of(x)), int(x.start), int(x.stop), bool(x.locked),
              task.areas is None or x.id in task.areas] for x in doc.used_layers()] if cleans else []
    return _sum({"format": IDENTITY, "frame": [doc.width, doc.height, doc.n_frames], "areas": areas,
                 "process": asdict(project.process) if cleans else None,
                 "export": asdict(project.export) if task.kind == "export" else None})


def identity(task: Task, as_named: bool = False) -> str:
    """What a job is asked to do, in a form that two jobs share only if they would do the same and may do the same:
    the same kind of work on the same video with the same project content (``basis``), for the same frames, repeating
    the same finished work, and for an export to the same place, with the same leave to replace a file there and to
    leave out frames that cannot be read. Empty if that cannot be said of this job.

    Not in it: the title, when it was added, how far it is, what it reported, and whatever else only describes.

    ``as_named``: for the name the export has now, not the one that was asked for (they differ for an export that
    was given a number because another job had its name)."""
    if not task.basis:
        return ""
    export = task.kind == "export"
    asked = {} if as_named else task.asked
    return _sum({"format": IDENTITY, "kind": task.kind, "project": task.project_id, "basis": task.basis,
                 "source": [task.source.get(k) for k in ("fingerprint", "path", "size", "mtime_ns")],
                 "ranges": _merged(task.ranges), "force": bool(task.force),
                 "only": sorted([int(a), int(b)] for a, b in task.only) if task.force and task.only else None,
                 "target": (asked.get("target") or targets.key(task.target)) if export else None,
                 "clean": bool(task.clean) if export else None,
                 "replace": bool(asked.get("replace", task.replace)) if export else None,
                 "recover": bool(task.recover) if export else None})


def _merged(ranges) -> list[list[int]]:
    """The frames that are meant, however they were listed."""
    out: list[list[int]] = []
    for a, b in sorted((int(a), int(b)) for a, b in ranges):
        if b <= a:
            continue
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def looks_of(document: MaskDocument, areas: list[str] | None = None) -> dict[str, str]:
    """Everything about each area that decides its result."""
    return {x.id: f"{x.fingerprint()} {document.settings_of(x)} {x.start} {x.stop}"
            for x in document.used_layers() if areas is None or x.id in areas}


class Queue(QObject):
    changed = Signal()  # Something about the list or a state.
    progressed = Signal()  # Only the numbers of the running task.
    finished = Signal(object)  # A task that is done, failed or stopped.
    news = Signal(object, dict)  # A message from the running task. See worker.py.
    emptied = Signal(list)  # Nothing is left that could start. The tasks that ended since work began.
    stuck = Signal(object)  # A task was put aside because something is wrong.
    unsaved = Signal(str)  # The list cannot be kept on disk, and why.
    kept = Signal()  # Whether the list is on disk changed, one way or the other. See ``persistence``.

    def __init__(self, engine: Engine | None, folder: Path, keep: Keep | None = None) -> None:
        """``folder`` is for the copies of projects, if nothing is kept on disk."""
        super().__init__()
        self.engine, self.folder, self.keep = engine, folder, keep
        self.tasks: list[Task] = []
        self.notes: list[str] = []  # What to tell about the list from the last time.
        self._soon = QTimer(self, singleShot=True, interval=250, timeout=self.save)
        self.changed.connect(self._soon.start)
        # While the list, or a job's copy of the project, could not be written.
        self._again = QTimer(self, interval=RETRY, timeout=self.save)
        # What ``kept`` told last: is the list written, and whose copies are not with it. It is told when the list
        # is saved, which follows every change at once, so that one trouble with the folder is told as one.
        self._said = (True, ())
        self.accepted = False  # The user said to go on without the list on disk.
        self.trouble = ""  # Why there is no place for the list at all, if so.
        if keep:
            self._load()
        self.held = ""  # Why nothing is started, if so.
        self.round: list[Task] = []  # What ended since the queue last had nothing to do.
        self._working = False
        self._run = 0  # Counts starts, so that late messages of an earlier one are recognised.
        self._paused_at = 0.0

    # -- on disk
    def _load(self) -> None:
        kept, self.notes = self.keep.load()
        for data in kept:
            data.pop("crashed", None)
            try:
                self.tasks.append(task := from_data(data, self.keep.folder))
                self.keep.adopt(task.file.name)
            except (TypeError, ValueError, KeyError, OSError):
                log.warning("A job could not be restored: %s", data.get("title"), exc_info=True)
                self.notes.append("A job from the last time could not be read and was left out.")
        if self.tasks:
            self.save()

    def save(self) -> bool:
        """Write the list. False if it is not on disk afterwards."""
        self._soon.stop()
        over = [t for t in self.tasks if t.state == DONE][HISTORY:]
        for task in over:
            self.tasks.remove(task)
        if not self.keep:
            return False
        before = self.keep.failed
        self._settle()
        ok = self.keep.save([to_data(t) for t in self.tasks])
        if ok:
            self._tidy()
        self._look()
        if not ok and not before:
            self.unsaved.emit(self.keep.failed)
        self._tell()
        return ok

    def _tell(self) -> None:
        """Say so when what is safe on disk has changed, and try again by itself while something is not."""
        if not self.keep:
            return
        now = self._safe()
        safe = now == (True, ())
        if safe:
            self._again.stop()
        elif not self._again.isActive():
            self._again.start()  # It may be a disk that is full for a moment, or a drive that comes back.
        if now != self._said:
            self._said = now
            self.accepted = self.accepted and not safe
            self.kept.emit()

    # -- the jobs' copies of the project
    def loose(self) -> list[Task]:
        """Jobs that could not go on after a restart, because their copy of the project is not with the list."""
        return [t for t in self.tasks if t.state != DONE and t.loose and not t.lost]

    def _safe(self) -> tuple[bool, tuple]:
        return not self.keep.failed, tuple(t.id for t in self.loose())

    def _bytes(self, task: Task) -> bytes | None:
        """The job's copy of the project as it was queued, or None if what is there is not that any more."""
        try:
            data = task.file.read_bytes()
        except (OSError, AttributeError):
            return None
        return data if digest(data) == task.snapshot.get("sum") else None

    def _settle(self) -> None:
        """Try again to put loose copies into the folder of the queue: the same bytes, never the project as it is
        now. What works is no longer loose, and the next list names it."""
        for task in self.loose():
            if (data := self._bytes(task)) is None:
                continue  # Nothing is left that could be kept. It stays named as not saved.
            try:
                copy = self.keep.store(task.id, data)
            except OSError as exc:
                task.loose = exc.strerror or str(exc)
                continue
            old, task.file, task.snapshot, task.loose = task.file, self.keep.folder / copy["name"], copy, ""
            if old.parent != self.keep.folder:
                old.unlink(missing_ok=True)
            log.info("The copy of the project of job %s is with the queue now", task.id)

    def _look(self, full: bool = False) -> None:
        """Are the copies still there that the list names? ``full`` compares their checksums as well."""
        for task in self.tasks:
            if task.state == DONE or task.loose or task.lost:
                continue
            if why := wrong(task.file, task.snapshot, full):
                log.error("The copy of the project of job %s is %s: %s", task.id, why, task.file)
                task.loose = GONE if why == "gone" else CHANGED

    def persistence(self) -> dict:
        """Whether the list is on disk. ``state``: ``saved``; ``unsaved``, when it was written before and the latest
        changes are not; ``never``, when nothing could be written since the window started; ``none``, when this queue
        is not meant to be kept. ``at_risk``: there are jobs that closing now would lose."""
        if not self.keep:
            return {"state": "none", "why": self.trouble, "at_risk": False, "accepted": False, "folder": ""}
        about, folder = self.unkept(), self.keep.folder
        # One word for everything: the list was written and every job's copy of the project is with it, or not.
        state = about["list"] if about["list"] != "saved" else "copies" if about["copies"] else "saved"
        why = f"{self.keep.failed.rstrip('.')} ({folder})" if self.keep.failed else \
            f"{about['copies'][0]['why'].rstrip('.')} ({folder})" if about["copies"] else ""
        return {"state": state, "why": why, "folder": str(folder), "at_risk": bool(about["jobs"]),
                "accepted": self.accepted and state != "saved"}

    def unkept(self) -> dict:
        """What exactly is not on disk, apart, because they are two different troubles. ``list``: the list of jobs,
        ``saved``, ``unsaved`` or ``never`` as in ``persistence``. ``copies``: the jobs whose copy of the project is
        not with the list, and why. ``jobs``: the ids of all jobs that closing now would lose."""
        if not self.keep:
            return {"list": "none", "copies": [], "jobs": []}
        listed = "saved" if not self.keep.failed else "unsaved" if self.keep.ever else "never"
        loose = self.loose()
        lost = [t for t in self.tasks if t.state != DONE and not t.lost] if listed != "saved" else loose
        return {"list": listed, "copies": [{"id": t.id, "title": t.title, "why": t.loose} for t in loose],
                "jobs": [t.id for t in lost]}

    def accept_unsaved(self) -> None:
        """The user knows, and wants to go on working. Nothing more is asked until it can be written again."""
        self.accepted = True
        self.kept.emit()

    def keep_in(self, folder: Path) -> str:
        """Keep the list in another folder from now on. Returns why not, or nothing if it worked."""
        if self.keep and folder == self.keep.folder:
            return "" if self.save() else f"{self.keep.failed.rstrip('.')} ({folder})"
        new, moved = Keep(folder), {}
        try:
            for task in self.tasks:
                # The bytes that were queued, compared with their checksum, from wherever they are now. That is how
                # a copy that only exists in a temporary folder comes to be kept as well.
                if task.state != DONE and (data := self._bytes(task)) is not None:
                    moved[task.id] = new.store(task.id, data)
        except OSError as exc:
            new.failed = exc.strerror or str(exc)
        listed = [{**to_data(t), "snapshot": moved[t.id], "loose": ""} if t.id in moved else to_data(t)
                  for t in self.tasks]
        if new.failed or not new.save(listed):
            why = f"{new.failed.rstrip('.')} ({folder})"
            new._prune(None)  # Only what was just put there. The old place is as it was, and stays in use.
            new.release()
            return why
        old, self.keep = self.keep, new
        for task in self.tasks:
            if task.id in moved:
                before, task.snapshot, task.loose = task.file, moved[task.id], ""
                task.file = new.folder / task.snapshot["name"]
                if old is None or before.parent != old.folder:
                    before.unlink(missing_ok=True)  # A temporary copy. Those in the old place go with its list.
        if old:  # Its list is in the new place now. Where the old place can still be written, nothing stays there.
            old.save([], closed=True)
            old.release()
        self.trouble, self.accepted = "", False
        self._again.stop()
        self.save()
        self.kept.emit()
        return ""

    def _closed(self) -> list[dict]:
        """The list as it is written when the window closes: what runs is interrupted, the rest stays as it is.
        Changes nothing, so that the window can stay open after all."""
        out = []
        for task in self.tasks:
            data = to_data(task)
            if task.state in (RUNNING, PAUSED, STOPPING):
                data["state"] = {STOPPING: STOPPED, PAUSED: WAITING}.get(task.state, INTERRUPTED)
                data["took"], data["hold"] = round(task.worked(), 1), HELD if task.state == PAUSED else ""
                if data["state"] == INTERRUPTED:
                    data["error"] = "CleanFrame was closed while this was running."
            elif task.state == WAITING and not task.hold:
                data["hold"] = RESTORED
            out.append(data)
        return out

    def save_for_closing(self) -> bool:
        """Write the list as it has to be found the next time. False if that did not work; see ``persistence``."""
        if not self.keep:
            return not any(t.state != DONE for t in self.tasks)
        self._soon.stop()
        self._settle()
        self._look(full=True)  # Now is the moment to be sure: every copy against its checksum.
        ok = self.keep.save(self._closed(), closed=True)
        self._look()
        self.kept.emit()
        return ok and not self.loose()

    def close(self) -> bool:
        """The window closes. What runs is interrupted, and everything else stays as it is. Returns whether the
        list is on disk."""
        self.held = "Closing."
        self._again.stop()
        if not self.keep:
            return False
        self._soon.stop()
        # Once more, although ``save_for_closing`` has just done it: the folder may have gone since, and what this
        # returns and logs has to be about the list that the next window will find.
        self._settle()
        self._look(full=True)
        ok = self.keep.save(self._closed(), closed=True)
        self._look()
        if not ok:
            log.error("The queue was not saved when the window closed: %s. Jobs in it: %d", self.keep.failed,
                      sum(t.state != DONE for t in self.tasks))
        for task in self.loose():
            log.error("Job %s (%s) cannot go on the next time: %s", task.id, task.title, task.loose)
        ok = ok and not self.loose()
        for task in self.tasks:
            if task.state in (RUNNING, PAUSED, STOPPING):
                task.took, was, task.began = task.worked(), task.state, 0.0
                task.state = {STOPPING: STOPPED, PAUSED: WAITING}.get(was, INTERRUPTED)
                task.hold = HELD if was == PAUSED else ""
                if task.state == INTERRUPTED:
                    task.error = "CleanFrame was closed while this was running."
            elif task.state == WAITING and not task.hold:
                task.hold = RESTORED
        self.keep.release()
        self.keep = None  # From now on the file may belong to another window.
        return ok

    def ready(self) -> list[Task]:
        """What will start by itself, one after the other."""
        return [t for t in self.waiting() if not t.hold]

    def last_of_round(self) -> bool:
        return not self.running() and not self.ready()

    def restored(self) -> list[Task]:
        """What came from the last time and could go on."""
        return [t for t in self.tasks if t.state == INTERRUPTED or (t.state == WAITING and t.hold == RESTORED)]

    def resume_all(self) -> None:
        """Go on with what came from the last time, in its old order."""
        for task in [*self.restored(), *(t for t in self.waiting() if t.hold == TROUBLE)]:
            if task.state == INTERRUPTED:
                self._fresh(task)
            task.hold = task.trouble = task.fault = ""
        self.held = ""
        self.changed.emit()
        self.next()

    # -- the list
    def running(self) -> Task | None:
        return next((t for t in self.tasks if t.state in (RUNNING, PAUSED, STOPPING)), None)

    def waiting(self) -> list[Task]:
        return [t for t in self.tasks if t.state == WAITING]

    def find(self, task_id: str) -> Task | None:
        return next((t for t in self.tasks if t.id == task_id), None)

    def twin(self, task: Task) -> Task | None:
        """The same request, if it is still to be done: one that would do the same and may do the same, see
        ``identity``. A job of which that cannot be said is nobody's twin."""
        mine = identity(task)
        # A job that was given a number is the request for the name that was asked for, and also the one for the
        # name it has now: asked for under either, it is this job.
        return next((t for t in self.tasks if t.state not in OVER and t is not task
                     and mine in (identity(t), identity(t, as_named=True))), None) if mine else None

    def add(self, task: Task, project: Project) -> Task:
        """Returns the task, or the one that was already queued for the same thing. An export whose name another one
        in the queue has already gets a number."""
        self._describe(task, project)
        task.source = dict(project.source)
        if task.kind == "export":
            task.settings = asdict(project.export)
        if twin := self.twin(task):
            if twin.hold == RESTORED:  # Asked for again, so there is no need to wait any longer.
                twin.hold = ""
                self.changed.emit()
                self.next()
            return twin
        if task.kind == "export" and targets.key(task.target) in self.targets():
            # What was asked for stays what makes this job the same as another: asked for again, it is this one.
            task.asked = {"target": targets.key(task.target), "replace": bool(task.replace)}
            task.target = str(targets.free(Path(task.target), self.targets()))
            task.title = f"Export “{Path(task.target).name}”" + task.title.partition("”")[2]
            task.replace = False
        self._copy(task, project)
        last = max((n for n, t in enumerate(self.tasks) if t.state not in OVER), default=-1)
        self.tasks.insert(last + 1, task)
        self.changed.emit()
        self.next()
        return task

    def targets(self, besides: Task | None = None) -> set[str]:
        """Where exports that are not done yet will be saved."""
        return {targets.key(t.target) for t in self.tasks if t.kind == "export" and t is not besides
                and (t.state not in OVER or t.state == INTERRUPTED)}

    @staticmethod
    def _describe(task: Task, project: Project) -> None:
        doc = project.document
        task.looks = looks_of(doc, task.areas)
        used = [x for x in doc.used_layers() if x.id in task.looks]
        task.names = [x.name for x in used]
        task.engines = list(dict.fromkeys(doc.settings_of(x).backend for x in used)) if task.clean else []
        task.outdated = ""
        task.basis = basis_of(task, project)

    def _copy(self, task: Task, project: Project) -> None:
        """Give the job a copy of the project as it is at this moment. It is written once, and what the list says
        about it (name, size, checksum) is about exactly these bytes."""
        before = task.file if task.file and (not self.keep or task.file.parent != self.keep.folder) else None
        made = self.folder / f"task {task.id} {uuid.uuid4().hex[:6]}.cleanframe"
        made.parent.mkdir(parents=True, exist_ok=True)
        project._write(made)
        data = made.read_bytes()
        task.file, task.snapshot, task.loose = made, {"name": "", "sum": digest(data), "size": len(data)}, ""
        if self.keep:
            try:
                copy = self.keep.store(task.id, data)
            except OSError as exc:
                # The folder of the queue cannot be written to. The job can still run from the copy that lasts as
                # long as the window. It is loose: ``persistence`` says so, and ``save`` tries again.
                log.warning("A job's copy of the project could not be kept with the queue", exc_info=True)
                task.loose = exc.strerror or str(exc) or NEVER
            else:
                task.file, task.snapshot = self.keep.folder / copy["name"], copy
                made.unlink(missing_ok=True)
        if before and before != task.file:
            before.unlink(missing_ok=True)  # An earlier temporary copy of this job.
        task.updated = time.time()

    def renew(self, task: Task, project: Project) -> Task | None:
        """A second task that does the same with the project as it is now. The first one stays."""
        if task.project_id != project.id:
            return None
        if task.kind == "export" and task.file and task.file.exists():
            project.export = Project.load(task.file).export
        new = Task(task.kind, task.title, task.project_id, task.video, areas=task.areas, ranges=list(task.ranges),
                   force=task.force, only=list(task.only) if task.only else None, target=task.target,
                   clean=task.clean, project_file=task.project_file, need=task.need)
        return self.add(new, project)

    def relink(self, source: dict) -> int:
        """The same video is somewhere else now. Returns how many tasks were changed. The content has been compared."""
        n = 0
        for task in self.tasks:
            if task.source.get("fingerprint") != source["fingerprint"] or task.source == source or \
                    task.state in (RUNNING, PAUSED, STOPPING, DONE):
                continue
            if self._bytes(task) is None:
                continue  # Its copy is not usable; starting it says so.
            project = Project.load(task.file)
            project.source = dict(source)
            self._copy(task, project)  # A new copy with a new name: one that the list names is never changed.
            task.source, n = dict(source), n + 1
            if task.fault in ("missing", "changed"):
                task.hold = task.trouble = task.fault = ""
        if n:
            self.changed.emit()
            self.next()
        return n

    def redirect(self, task: Task, target: str, replace: bool) -> None:
        """Save an export somewhere else."""
        task.target, task.replace, task.asked = target, replace, {}
        task.title = f"Export “{Path(target).name}”" + task.title.partition("”")[2]
        if task.fault == "target":
            task.hold = task.trouble = task.fault = ""
        self.changed.emit()
        if task.state == FAILED and task.finished.get("file"):
            self.retry(task.id)  # The video is finished and waits for a name. This is the new one.
        else:
            self.next()

    def hold(self, task_id: str, on: bool) -> None:
        """Let a waiting task wait although it is its turn, or no longer."""
        task = self.find(task_id)
        if task and task.state == WAITING:
            task.hold, task.trouble, task.fault = HELD if on else "", "", ""
            self.changed.emit()
            self.next()

    def refresh(self, task: Task, project: Project) -> None:
        """Give a waiting task the project as it is now. Not one whose video is finished and waits for a name: that
        video was made from the areas as they were, and saving it must not say otherwise."""
        if task.finished.get("file") and Path(task.finished["file"]).is_file():
            return
        if task.state in (WAITING, *AGAIN) and task.project_id == project.id and task.file:
            # An export keeps how it was to be encoded; only the areas are taken as they are now.
            project.export = Project.load(task.file).export if task.kind == "export" else project.export
            self._describe(task, project)
            self._copy(task, project)
            self.changed.emit()

    def compare(self, project_id: str, document: MaskDocument) -> None:
        """Mark tasks whose areas have changed since they were queued."""
        now, changed = looks_of(document), False
        names = {x.id: x.name for x in document.layers}
        for task in self.tasks:
            if task.project_id != project_id or task.state in (FAILED, STOPPED) or not task.clean:
                continue
            different = [names.get(a, "An area that was deleted") for a, look in task.looks.items()
                         if now.get(a) != look]
            task.edited = list(different)
            if task.areas is None:
                different += [names[a] for a in now if a not in task.looks]
            text = f"{' and '.join(different)} changed after this was queued" if different else ""
            if text != task.outdated:
                task.outdated, changed = text, True
        if changed:
            self.changed.emit()

    def move(self, task_id: str, by: int) -> None:
        """Change the order of waiting tasks."""
        places = [n for n, t in enumerate(self.tasks) if t.state == WAITING]
        here = next((k for k, n in enumerate(places) if self.tasks[n].id == task_id), None)
        if here is not None and 0 <= here + by < len(places):
            a, b = places[here], places[here + by]
            self.tasks.insert(b, self.tasks.pop(a))
            self.changed.emit()

    def remove(self, task_id: str) -> None:
        """Take a waiting or finished task off the list."""
        task = self.find(task_id)
        if task and task is not self.running():
            self.tasks.remove(task)
            self._forget(task)
            self.changed.emit()

    def clear_history(self) -> None:
        for task in [t for t in self.tasks if t.state in OVER]:
            if task.state == FAILED and Path(task.finished.get("file") or "-").is_file():
                continue  # Its video is finished and has no name yet. Clearing the list is not what decides on it.
            self.tasks.remove(task)
            self._forget(task)
        self.changed.emit()

    def records(self, task: Task) -> Path:
        """Where the job writes the lists of its report that are too long for the list of jobs, uncut. The file is
        there only if a list was cut, and goes when the job is taken off the list."""
        return (self.keep.folder if self.keep else self.folder) / f"{task.id}.records"

    def _tidy(self) -> None:
        """Remove the uncut lists of jobs that are not in the queue any more."""
        known = {t.id for t in self.tasks}
        with contextlib.suppress(OSError):
            for file in (self.keep.folder if self.keep else self.folder).glob("*.records"):
                if file.stem not in known:
                    file.unlink(missing_ok=True)

    def _forget(self, task: Task) -> None:
        """The job needs its copy of the project no longer. One in the folder of the queue stays until neither the
        list nor its backup names it (``Keep._prune``): the backup could not be used without it."""
        if task.file and (not self.keep or task.file.parent != self.keep.folder):
            task.file.unlink(missing_ok=True)

    def retry(self, task_id: str) -> None:
        """Do a failed or stopped task again, from the same copy. What it finished before is reused."""
        task = self.find(task_id)
        saving = bool(task and task.state == FAILED and Path(task.finished.get("file") or "-").is_file())
        if not task or task.state not in AGAIN or not (saving or (not task.lost and task.file and task.file.exists())):
            return
        self.tasks.remove(task)
        last = max((n for n, t in enumerate(self.tasks) if t.state not in OVER), default=-1)
        self.tasks.insert(last + 1, task)
        self._fresh(task)
        self.held = ""
        self.changed.emit()
        self.next()

    def recover(self, task_id: str) -> None:
        """Do a failed export again and let it leave out the frames that cannot be read. Only this one job."""
        task = self.find(task_id)
        if task and task.kind == "export" and task.state == FAILED and task.details.get("recoverable"):
            task.recover = True
            self.retry(task_id)

    @staticmethod
    def _fresh(task: Task) -> None:
        task.state, task.stage, task.overall, task.about, task.busy = WAITING, "", 0.0, {}, {}
        task.error = task.hint = task.note = task.hold = task.trouble = task.fault = task.phase = ""
        task.details = {}
        task.began = task.ended = task.rested = task.took = 0.0
        task.pace = Pace()

    # -- running
    def release(self) -> None:
        self.held = ""
        self.changed.emit()
        self.next()

    def next(self) -> None:
        if self.held or self.running() or not self.engine or not self.engine.hardware or self.engine.busy():
            return None
        for task in self.ready():
            saving = task.kind == "export" and Path(task.finished.get("file") or "-").is_file()
            if task.file and not saving and self._bytes(task) is None:
                self._spoiled(task)
                continue
            fault, trouble = self.obstacle(task, saving)
            if not fault:
                return self._start(task)
            task.hold, task.fault, task.trouble = TROUBLE, fault, trouble
            self.changed.emit()
            self.stuck.emit(task)
        if self._working:
            self._working = False
            self.emptied.emit(list(self.round))
        return None

    def _spoiled(self, task: Task) -> None:
        """The job's copy of the project is not what was queued. Running it would do something nobody asked for."""
        why = wrong(task.file, task.snapshot)
        task.loose, task.lost = "", True
        task.error = f"{GONE if why == 'gone' else CHANGED}, so it was not started."
        task.hint = "Queue it again from the project. This one can only be taken off the list."
        log.error("Job %s was not started: %s (%s)", task.id, task.error, task.file)
        self._end(task, FAILED)

    @staticmethod
    def obstacle(task: Task, saving: bool = False) -> tuple[str, str]:
        """What keeps a task from starting: the kind, and an explanation. Two empty texts if nothing does. The worker
        compares the content of the video as well.

        ``saving``: the job only gives a finished video its name. That reads nothing of the source video, so what
        has become of that does not matter, and it needs room only if the video goes to another drive."""
        if saving:
            kept, target = Path(task.finished["file"]), Path(task.target)
            if task.source and targets.same_file(task.target, task.source.get("path", "")):
                return "target", "This export would replace the original video."
            need = 0
            with contextlib.suppress(OSError):
                if kept.parent.resolve() != target.parent.resolve():
                    need = kept.stat().st_size
            trouble = targets.place_trouble(target, need)
            return ("target", trouble) if trouble else ("", "")
        if task.source:
            path = Path(task.source["path"])
            try:
                stat = path.stat()
            except OSError:
                return "missing", f"The video is not there any more: {path}"
            if (stat.st_size, stat.st_mtime_ns) != (task.source["size"], task.source["mtime_ns"]):
                return "changed", f"The video was changed or replaced after this was queued: {path}"
            if task.kind == "export" and targets.same_file(task.target, path):
                return "target", "This export would replace the original video."
        if task.kind == "export" and (trouble := targets.place_trouble(Path(task.target), task.need)):
            return "target", trouble
        return "", ""

    def _start(self, task: Task) -> None:
        self._run += 1
        run = self._run
        if not self._working:
            self._working, self.round = True, []
        task.state, task.began, task.stage = RUNNING, time.monotonic(), "Preparing"

        def mine(action: Callable) -> Callable:
            return lambda *a: action(task, *a) if run == self._run and self.running() is task else None

        asked = []  # The request, once it is made: a failure may bring more than words.
        calls = {"done": mine(self._done), "status": mine(self._status), "cancelled": mine(self._stopped),
                 "event": mine(self._event), "records": str(self.records(task)),
                 "failed": mine(lambda t, m, h: self._failed(t, m, h, getattr(asked[0], "details", {}) if asked
                                                             else {}))}
        if task.kind == "export" and task.finished.get("file") and Path(task.finished["file"]).is_file():
            # The video itself is finished. Only its name is missing, and only that is done.
            task.stage = "Saving the finished video"
            asked.append(self.engine.request(
                "publish", finished=task.finished, target=task.target, replace=task.replace,
                source=task.source.get("path", ""), **{k: v for k, v in calls.items() if k != "records"}))
        elif task.kind == "export":
            task.finished = {}
            asked.append(self.engine.request(
                "export", project=str(task.file), target=task.target, clean=task.clean,
                range=task.ranges[0] if task.ranges else None, replace=task.replace, recover=task.recover, **calls))
        else:
            asked.append(self.engine.request("reconstruct", project=str(task.file), ranges=task.ranges,
                                             areas=task.areas, force=task.force, quick=task.quick, only=task.only,
                                             **calls))
        self.changed.emit()

    def _status(self, task: Task, message: dict) -> None:
        task.stage, task.about = message["stage"], {k: v for k, v in message.items() if k not in ("id", "event")}
        task.overall = max(task.overall, message.get("overall", 0.0))
        task.pace.add(task.worked(), task.overall)
        phase = "file" if task.stage.startswith(("Exporting", "Copying", "Checking the result")) else "ai"
        if phase != task.phase:  # After a crash, this tells what can go on and what begins again.
            task.phase = phase
            self._soon.start()
        self.progressed.emit()

    def _event(self, task: Task, message: dict) -> None:
        if "partial" in message:
            task.partial = message["partial"]
            self._soon.start()
            return
        if "validated" in message:  # The file is complete and checked. From here on it is the finished video.
            said = dict(message["validated"])
            task.partial = said.pop("file")
            task.finished = {"file": task.partial, "expect": said.pop("expect", {}), "result": said}
            self.save()  # At once: if CleanFrame ends now, the next window must know what that file is.
            return
        if "note" in message:
            task.note = message["note"]
        elif "busy" in message:
            task.busy = {message["area"]: tuple(message["busy"])}
        self.news.emit(task, message)

    def _end(self, task: Task, state: str) -> None:
        if task.state == PAUSED:
            task.rested += time.monotonic() - self._paused_at
        task.state, task.ended, task.updated, task.partial = state, time.monotonic(), time.time(), ""
        if state == DONE:
            task.overall, task.finished = 1.0, {}
            self._forget(task)
        elif state == STOPPED:
            task.finished = {}
        self.round.append(task)
        self.finished.emit(task)
        self.changed.emit()
        QTimer.singleShot(0, self, self.next)

    def _done(self, task: Task, reply: dict) -> None:
        task.reply = reply
        self._end(task, DONE)

    def _failed(self, task: Task, message: str, hint: str, details: dict | None = None) -> None:
        task.error, task.hint, task.details = message, hint, details or {}
        if task.details.get("publication"):
            # Kept apart from the words about the failure: what saving the finished video later needs.
            d = task.details
            # Saving a kept video failed again: what is known of it from the export itself stays known.
            before = task.finished if task.finished.get("file") == d.get("kept") else {}
            task.finished = {**before, "file": d["kept"], **{
                k: d[k] for k in ("expect", "result", "summary", "diagnostics") if d.get(k)}} if d.get("kept") else {}
            for key in ("expect", "result"):
                task.finished and task.finished.setdefault(key, {})
            task.details = {k: d[k] for k in ("kept", "target", "publication", "reason", "left") if k in d}
        elif task.finished.get("file"):
            # It failed after its video was finished and checked (the engine stopped, or something went wrong after
            # the last check). The video is not thrown away for that: it has its name by now, or it is kept.
            if _became(task, "the engine stopped") == "kept":
                kept = Path(task.finished["file"]).name
                task.error = message  # What went wrong stays what is said, with what became of the video.
                task.hint = (f"{hint} The video itself is finished and was kept in the same folder as “{kept}”. Try "
                             "again to save it, or save it elsewhere; nothing has to be made again.").strip()
                task.details["reason"] = message
        if self.engine.process is None or not self.engine.hardware:
            self.held = "The processing engine is not running."
        self._end(task, DONE if task.state == DONE else FAILED)

    def _stopped(self, task: Task) -> None:
        # Stopped in the moment after its video was finished and checked: it is saved, or kept to be saved.
        how = _became(task, "the export was stopped") if task.finished.get("file") else ""
        self._end(task, {"done": DONE, "kept": FAILED}.get(how, STOPPED))

    def pause(self) -> None:
        if (task := self.running()) and task.state == RUNNING:
            task.state, self._paused_at = PAUSED, time.monotonic()
            self.engine.control("pause")
            self.changed.emit()

    def resume(self) -> None:
        if (task := self.running()) and task.state == PAUSED:
            task.state = RUNNING
            task.rested += time.monotonic() - self._paused_at
            self.engine.control("resume")
            self.changed.emit()

    def cancel(self) -> None:
        """Stop the running task. What it finished is kept, and the next one begins."""
        if (task := self.running()) and task.state != STOPPING:
            if task.state == PAUSED:
                task.rested += time.monotonic() - self._paused_at
            task.state = STOPPING
            self.engine.control("cancel")
            self.changed.emit()

    def cancel_all(self) -> None:
        for task in self.waiting():
            self.tasks.remove(task)
            self._forget(task)
        self.cancel()
        self.changed.emit()
