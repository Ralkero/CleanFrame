"""Work waiting for the AI engine: one task at a time, each with its own copy of the project.

A copy means that the user can go on painting while something runs or waits. If an area changes after it was queued, the
task is marked as outdated: it still makes what it was asked for, which stays valid for undo, and says that it is not
what is on screen. ``refresh`` gives a waiting task the present state instead.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from ..masks import MaskDocument
from ..project import Project
from .engine import Engine

log = logging.getLogger(__name__)
WAITING, RUNNING, PAUSED, STOPPING = "waiting", "running", "paused", "stopping"
DONE, FAILED, STOPPED = "done", "failed", "stopped"
OVER = (DONE, FAILED, STOPPED)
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

    def worked(self, now: float | None = None) -> float:
        if not self.began:
            return 0.0
        return max(0.0, (self.ended or now or time.monotonic()) - self.began - self.rested)

    @property
    def quick(self) -> bool:
        return self.kind == "frame"


def looks_of(document: MaskDocument, areas: list[str] | None = None) -> dict[str, str]:
    """Everything about each area that decides its result."""
    return {x.id: f"{x.fingerprint()} {document.settings_of(x)} {x.start} {x.stop}"
            for x in document.used_layers() if areas is None or x.id in areas}


class Queue(QObject):
    changed = Signal()  # Something about the list or a state.
    progressed = Signal()  # Only the numbers of the running task.
    finished = Signal(object)  # A task that is done, failed or stopped.
    news = Signal(object, dict)  # A message from the running task. See worker.py.

    def __init__(self, engine: Engine | None, folder: Path) -> None:
        super().__init__()
        self.engine, self.folder = engine, folder
        self.tasks: list[Task] = []
        self.held = ""  # Why nothing is started, if so.
        self._run = 0  # Counts starts, so that late messages of an earlier one are recognised.
        self._paused_at = 0.0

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
        """Returns the task, or the one that was already queued for the same thing."""
        self._describe(task, project)
        if twin := self.twin(task):
            return twin
        self._copy(task, project)
        last = max((n for n, t in enumerate(self.tasks) if t.state not in OVER), default=-1)
        self.tasks.insert(last + 1, task)
        self.changed.emit()
        self.next()
        return task

    @staticmethod
    def _describe(task: Task, project: Project) -> None:
        doc = project.document
        task.looks = looks_of(doc, task.areas)
        used = [x for x in doc.used_layers() if x.id in task.looks]
        task.names = [x.name for x in used]
        task.engines = list(dict.fromkeys(doc.settings_of(x).backend for x in used)) if task.clean else []
        task.outdated = ""

    def _copy(self, task: Task, project: Project) -> None:
        task.file = self.folder / f"task {task.id}.cleanframe"
        project._write(task.file)

    def refresh(self, task: Task, project: Project) -> None:
        """Give a waiting task the project as it is now."""
        if task.state == WAITING and task.project_id == project.id:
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
        if not task or task.state not in (FAILED, STOPPED) or not (task.file and task.file.exists()):
            return
        self.tasks.remove(task)
        last = max((n for n, t in enumerate(self.tasks) if t.state not in OVER), default=-1)
        self.tasks.insert(last + 1, task)
        task.state, task.stage, task.overall, task.about, task.busy = WAITING, "", 0.0, {}, {}
        task.error = task.hint = task.note = ""
        task.began = task.ended = task.rested = 0.0
        task.pace = Pace()
        self.held = ""
        self.changed.emit()
        self.next()

    # -- running
    def hold(self, why: str) -> None:
        self.held = why
        self.changed.emit()

    def release(self) -> None:
        self.held = ""
        self.changed.emit()
        self.next()

    def next(self) -> None:
        if self.held or self.running() or not self.engine or not self.engine.hardware or self.engine.busy():
            return
        waiting = self.waiting()
        if waiting:
            self._start(waiting[0])

    def _start(self, task: Task) -> None:
        self._run += 1
        run = self._run
        task.state, task.began, task.stage = RUNNING, time.monotonic(), "Preparing"

        def mine(action: Callable) -> Callable:
            return lambda *a: action(task, *a) if run == self._run and self.running() is task else None

        calls = {"done": mine(self._done), "failed": mine(self._failed), "status": mine(self._status),
                 "cancelled": mine(self._stopped), "event": mine(self._event)}
        if task.kind == "export":
            self.engine.request("export", project=str(task.file), target=task.target, clean=task.clean,
                                range=task.ranges[0] if task.ranges else None, replace=task.replace, **calls)
        else:
            self.engine.request("reconstruct", project=str(task.file), ranges=task.ranges, areas=task.areas,
                                force=task.force, quick=task.quick, **calls)
        self.changed.emit()

    def _status(self, task: Task, message: dict) -> None:
        task.stage, task.about = message["stage"], {k: v for k, v in message.items() if k not in ("id", "event")}
        task.overall = max(task.overall, message.get("overall", 0.0))
        task.pace.add(task.worked(), task.overall)
        self.progressed.emit()

    def _event(self, task: Task, message: dict) -> None:
        if "note" in message:
            task.note = message["note"]
        elif "busy" in message:
            task.busy = {message["area"]: tuple(message["busy"])}
        self.news.emit(task, message)

    def _end(self, task: Task, state: str) -> None:
        if task.state == PAUSED:
            task.rested += time.monotonic() - self._paused_at
        task.state, task.ended = state, time.monotonic()
        if state == DONE:
            task.overall = 1.0
            self._forget(task)
        self.finished.emit(task)
        self.changed.emit()
        QTimer.singleShot(0, self, self.next)

    def _done(self, task: Task, reply: dict) -> None:
        task.reply = reply
        self._end(task, DONE)

    def _failed(self, task: Task, message: str, hint: str) -> None:
        task.error, task.hint = message, hint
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
