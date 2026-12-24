"""The window's side of the inference process."""

from __future__ import annotations

import itertools
import json
import logging
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal

log = logging.getLogger(__name__)


@dataclass
class Job:
    id: int
    op: str
    done: Callable[[dict], None]
    failed: Callable[[str, str], None]
    progress: Callable[[str, float], None] = lambda stage, fraction: None
    cancelled: Callable[[], None] = lambda: None
    event: Callable[[dict], None] = lambda message: None  # A note, or frames of an area started or finished.


def _python() -> str:
    """The console interpreter: ``pythonw``, which the launcher uses, handles pipes differently."""
    console = Path(sys.executable).with_name("python.exe")
    return str(console) if Path(sys.executable).name.lower() == "pythonw.exe" and console.exists() else sys.executable


class Engine(QObject):
    """Starts the worker, sends it jobs, and survives it crashing."""

    ready = Signal(dict)  # Hardware description.
    lost = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._ids = itertools.count(1)
        self._jobs: dict[int, Job] = {}
        self._buffer = b""
        self._closing = False
        self.hardware: dict = {}
        self.process: QProcess | None = None
        self._start()

    def _start(self) -> None:
        self._buffer = b""
        process = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUTF8", "1")
        process.setProcessEnvironment(env)
        process.setStandardErrorFile(QProcess.nullDevice())
        process.readyReadStandardOutput.connect(self._read)
        process.finished.connect(self._ended)
        process.start(_python(), ["-m", "cleanframe.worker"])
        self.process = process
        self.request("hello", done=self._hello, failed=lambda m, h: log.warning("Hardware check failed: %s %s", m, h))

    def _hello(self, reply: dict) -> None:
        self.hardware = reply["hardware"]
        self.ready.emit(self.hardware)

    def request(self, op: str, *, done, failed, progress=None, cancelled=None, event=None, **data) -> Job:
        job = Job(next(self._ids), op, done, failed)
        if progress:
            job.progress = progress
        if cancelled:
            job.cancelled = cancelled
        if event:
            job.event = event
        self._jobs[job.id] = job
        self._write({"id": job.id, "op": op, **data})
        return job

    def control(self, op: str) -> None:
        """``cancel``, ``pause`` or ``resume`` the running job."""
        self._write({"op": op})
        if op == "cancel":
            running = [j for j in self._jobs.values() if j.op != "hello"]
            # One GPU call can take a while. If it takes too long, end the process: finished work is on disk.
            QTimer.singleShot(12000, lambda: self._force_stop(running))

    def _force_stop(self, jobs: list[Job]) -> None:
        if any(j.id in self._jobs for j in jobs) and self.process:
            log.warning("The worker did not stop in time; restarting it")
            for j in jobs:
                if self._jobs.pop(j.id, None):
                    j.cancelled()
            self.process.kill()

    def _write(self, message: dict) -> None:
        self.process.write(json.dumps(message).encode() + b"\n")

    def _read(self) -> None:
        self._buffer += bytes(self.process.readAllStandardOutput())
        *lines, self._buffer = self._buffer.split(b"\n")
        for line in lines:
            message = json.loads(line)
            event = message["event"]
            find = self._jobs.get if event in ("progress", "event") else self._jobs.pop
            job = find(message["id"], None)
            if job is None:
                continue
            if event == "progress":
                job.progress(message["stage"], message["fraction"])
            elif event == "event":
                job.event(message)
            elif event == "done":
                job.done(message)
            elif event == "cancelled":
                job.cancelled()
            else:
                job.failed(message["message"], message.get("hint", ""))

    def _ended(self) -> None:
        if self._closing:
            return
        jobs, self._jobs = list(self._jobs.values()), {}
        self.lost.emit()
        crashed_at_start = any(j.op == "hello" for j in jobs)
        if not crashed_at_start:  # Do not loop if it can never start.
            self._start()
        for job in jobs:
            job.failed("The processing engine stopped unexpectedly.",
                       "This can happen if the graphics driver resets or memory runs out. Finished work was kept, so "
                       "trying again continues where it stopped.")

    def close(self) -> None:
        self._closing = True
        if self.process and self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.closeWriteChannel()  # The worker exits when its input ends.
            if not self.process.waitForFinished(6000 if os.environ.get("CI") else 3000):
                self.process.kill()
                self.process.waitForFinished(2000)
