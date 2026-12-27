"""Work waiting for the AI engine: one task at a time, each with its own copy of the project.

A copy means that the user can go on painting while something runs or waits. If an area changes after it was queued, the
task is marked as outdated: it still makes what it was asked for, which stays valid for undo, and says that it is not
what is on screen. ``refresh`` gives a waiting task the present state instead, and ``renew`` makes a second one with it.

The list is kept on disk, see keep.py. What a window finds there when it starts waits until the user says so, and what
was running when the last one ended is *interrupted*, never done. Going on with it uses all pictures that were finished.
Only a video file that was being written has to be written again from its start.

Before a task starts, its video and its target are looked at. If something is wrong, the task is put aside with an
explanation and the next one starts.
"""

from __future__ import annotations

import logging
import re
import shutil
import time
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from ..masks import MaskDocument
from ..project import Project
from . import targets
from .engine import Engine
from .keep import Keep

log = logging.getLogger(__name__)
WAITING, RUNNING, PAUSED, STOPPING = "waiting", "running", "paused", "stopping"
DONE, FAILED, STOPPED, INTERRUPTED = "done", "failed", "stopped", "interrupted"
AGAIN = (FAILED, STOPPED, INTERRUPTED)  # Can be tried again, or continued.
OVER = (DONE, *AGAIN)
RETRY = 20_000  # Milliseconds between attempts to write a list that could not be written.
#: Why a waiting task does not start by itself: it came from the last time, the user paused it, or something is wrong.
RESTORED, HELD, TROUBLE = "restored", "paused", "trouble"
HISTORY = 60  # How many finished tasks are remembered.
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
    looks: dict[str, str] = field(default_factory=dict)  # What each area was like when it was queued.
    areas: list[str] | None = None  # Ids, or None for all.
    names: list[str] = field(default_factory=list)
    engines: list[str] = field(default_factory=list)
    ranges: list[tuple[int, int]] = field(default_factory=list)
    force: bool = False
    target: str = ""
    clean: bool = True
    replace: bool = False  # Whether the user agreed to replace a file that already has the name.
    only: list | None = None  # With ``force``: repeat just the runs from and to these frames.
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
        out["reply"] = {**task.reply, "summary": {k: v for k, v in task.reply["summary"].items() if k != "log"}}
    return out


def from_data(data: dict, folder: Path) -> Task:
    """Raises if it makes no sense."""
    known = {f.name for f in fields(Task)} - PASSING | {"overall"}
    task = Task(**{k: v for k, v in data.items() if k in known})
    task.ranges = [(int(a), int(b)) for a, b in task.ranges]
    if task.state not in (WAITING, RUNNING, PAUSED, STOPPING, *OVER) or task.kind not in KINDS or \
            not re.fullmatch(r"[0-9a-f]{4,32}", task.id) or not isinstance(task.source, dict):
        raise ValueError(f"{task.kind} {task.state}")
    task.file = folder / f"{task.id}.cleanframe"
    if task.state in (RUNNING, PAUSED, STOPPING):  # Its window ended without a word.
        task.state = INTERRUPTED
        task.error = "CleanFrame ended while this was running."
    if task.state != DONE and not task.file.is_file():
        task.state, task.hold = FAILED, ""
        task.error, task.hint = "Its copy of the project is gone, so it cannot go on.", "Take it off the list."
    if task.state == WAITING and not task.hold:
        task.hold = RESTORED
    if task.state == INTERRUPTED:
        task.hint = ("The pictures that were finished are used again. The video file has to be written from its start."
                     if task.phase == "file" else "Going on uses everything that was finished.")
        if ".exporting-" in Path(task.partial).name:
            Path(task.partial).unlink(missing_ok=True)
        task.partial = ""
    return task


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
        self._again = QTimer(self, interval=RETRY, timeout=self.save)  # While the list could not be written.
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
                self.tasks.append(from_data(data, self.keep.folder))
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
        ok = self.keep.save([to_data(t) for t in self.tasks])
        if not ok and not before:
            self.unsaved.emit(self.keep.failed)
        if ok:
            self._again.stop()
        elif not self._again.isActive():
            self._again.start()  # It may be a disk that is full for a moment, or a drive that comes back.
        if bool(before) != bool(self.keep.failed):
            self.accepted = self.accepted and not ok
            self.kept.emit()
        return ok

    def persistence(self) -> dict:
        """Whether the list is on disk. ``state``: ``saved``; ``unsaved``, when it was written before and the latest
        changes are not; ``never``, when nothing could be written since the window started; ``none``, when this queue
        is not meant to be kept. ``at_risk``: there are jobs that closing now would lose."""
        if not self.keep:
            return {"state": "none", "why": self.trouble, "at_risk": False, "accepted": False, "folder": ""}
        state = "saved" if not self.keep.failed else "unsaved" if self.keep.ever else "never"
        why = f"{self.keep.failed.rstrip('.')} ({self.keep.folder})" if self.keep.failed else ""
        return {"state": state, "why": why, "folder": str(self.keep.folder),
                "at_risk": state != "saved" and any(t.state != DONE for t in self.tasks),
                "accepted": self.accepted and state != "saved"}

    def accept_unsaved(self) -> None:
        """The user knows, and wants to go on working. Nothing more is asked until it can be written again."""
        self.accepted = True
        self.kept.emit()

    def keep_in(self, folder: Path) -> str:
        """Keep the list in another folder from now on. Returns why not, or nothing if it worked."""
        new, copied = Keep(folder), []
        try:
            folder.mkdir(parents=True, exist_ok=True)
            for task in self.tasks:
                if task.file and task.file.is_file() and task.file != new.snapshot(task.id):
                    shutil.copy2(task.file, new.snapshot(task.id))
                    copied.append(task)
        except OSError as exc:
            new.failed = exc.strerror or str(exc)
        if new.failed or not new.save([to_data(t) for t in self.tasks]):
            for task in copied:
                new.snapshot(task.id).unlink(missing_ok=True)
            new.release()
            return f"{new.failed.rstrip('.')} ({folder})"
        old, self.keep = self.keep, new
        for task in copied:
            task.file = new.snapshot(task.id)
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
        ok = self.keep.save(self._closed(), closed=True)
        self.kept.emit()
        return ok

    def close(self) -> bool:
        """The window closes. What runs is interrupted, and everything else stays as it is. Returns whether the
        list is on disk."""
        self.held = "Closing."
        self._again.stop()
        if not self.keep:
            return False
        self._soon.stop()
        ok = self.keep.save(self._closed(), closed=True)
        if not ok:
            log.error("The queue was not saved when the window closed: %s. Jobs in it: %d", self.keep.failed,
                      sum(t.state != DONE for t in self.tasks))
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
        """The same request, if it is still to be done."""
        return next((t for t in self.tasks if t.state not in OVER and t is not task and (
            t.kind, t.project_id, t.looks, t.areas, t.ranges, t.force, t.target) == (
            task.kind, task.project_id, task.looks, task.areas, task.ranges, task.force, task.target)), None)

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

    def _copy(self, task: Task, project: Project) -> None:
        task.file = self.keep.snapshot(task.id) if self.keep else self.folder / f"task {task.id}.cleanframe"
        try:
            task.file.parent.mkdir(parents=True, exist_ok=True)
            project._write(task.file)
        except OSError:
            if not self.keep:
                raise
            # The folder of the queue cannot be written to. The job can still run from a copy that lasts as long as
            # the window; saving the list will say that it is not on disk.
            log.warning("A job's copy of the project could not be kept with the queue", exc_info=True)
            task.file = self.folder / f"task {task.id}.cleanframe"
            task.file.parent.mkdir(parents=True, exist_ok=True)
            project._write(task.file)
        task.updated = time.time()

    def renew(self, task: Task, project: Project) -> Task | None:
        """A second task that does the same with the project as it is now. The first one stays."""
        if task.project_id != project.id:
            return None
        if task.kind == "export" and task.file and task.file.exists():
            project.export = Project.load(task.file).export
        new = Task(task.kind, task.title, task.project_id, task.video, areas=task.areas, ranges=list(task.ranges),
                   force=task.force, target=task.target, clean=task.clean, project_file=task.project_file,
                   need=task.need)
        return self.add(new, project)

    def relink(self, source: dict) -> int:
        """The same video is somewhere else now. Returns how many tasks were changed. The content has been compared."""
        n = 0
        for task in self.tasks:
            if task.source.get("fingerprint") != source["fingerprint"] or task.source == source or \
                    task.state in (RUNNING, PAUSED, STOPPING, DONE):
                continue
            project = Project.load(task.file)
            project.source = dict(source)
            project._write(task.file)
            task.source, n = dict(source), n + 1
            if task.fault in ("missing", "changed"):
                task.hold = task.trouble = task.fault = ""
        if n:
            self.changed.emit()
            self.next()
        return n

    def redirect(self, task: Task, target: str, replace: bool) -> None:
        """Save an export somewhere else."""
        task.target, task.replace = target, replace
        task.title = f"Export “{Path(target).name}”" + task.title.partition("”")[2]
        if task.fault == "target":
            task.hold = task.trouble = task.fault = ""
        self.changed.emit()
        self.next()

    def hold(self, task_id: str, on: bool) -> None:
        """Let a waiting task wait although it is its turn, or no longer."""
        task = self.find(task_id)
        if task and task.state == WAITING:
            task.hold, task.trouble, task.fault = HELD if on else "", "", ""
            self.changed.emit()
            self.next()

    def refresh(self, task: Task, project: Project) -> None:
        """Give a waiting task the project as it is now."""
        if task.state in (WAITING, *AGAIN) and task.project_id == project.id and task.file:
            settings = Project.load(task.file).export if task.kind == "export" else project.export
            self._describe(task, project)
            project.export = settings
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
            self.tasks.remove(task)
            self._forget(task)
        self.changed.emit()

    @staticmethod
    def _forget(task: Task) -> None:
        if task.file:
            task.file.unlink(missing_ok=True)

    def retry(self, task_id: str) -> None:
        """Do a failed or stopped task again, from the same copy. What it finished before is reused."""
        task = self.find(task_id)
        if not task or task.state not in AGAIN or not (task.file and task.file.exists()):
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
            fault, trouble = self.obstacle(task)
            if not fault:
                return self._start(task)
            task.hold, task.fault, task.trouble = TROUBLE, fault, trouble
            self.changed.emit()
            self.stuck.emit(task)
        if self._working:
            self._working = False
            self.emptied.emit(list(self.round))
        return None

    @staticmethod
    def obstacle(task: Task) -> tuple[str, str]:
        """What keeps a task from starting: the kind, and an explanation. Two empty texts if nothing does. The worker
        compares the content of the video as well."""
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
                 "event": mine(self._event),
                 "failed": mine(lambda t, m, h: self._failed(t, m, h, getattr(asked[0], "details", {}) if asked
                                                             else {}))}
        if task.kind == "export":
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
            task.overall = 1.0
            self._forget(task)
        self.round.append(task)
        self.finished.emit(task)
        self.changed.emit()
        QTimer.singleShot(0, self, self.next)

    def _done(self, task: Task, reply: dict) -> None:
        task.reply = reply
        self._end(task, DONE)

    def _failed(self, task: Task, message: str, hint: str, details: dict | None = None) -> None:
        task.error, task.hint, task.details = message, hint, details or {}
        if self.engine.process is None or not self.engine.hardware:
            self.held = "The processing engine is not running."
        self._end(task, FAILED)

    def _stopped(self, task: Task) -> None:
        self._end(task, STOPPED)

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
