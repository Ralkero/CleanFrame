"""The window's side of the inference process."""

from __future__ import annotations

import itertools
import json
import logging
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal

from .. import paths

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
    status: Callable[[dict], None] = lambda message: None  # All that a progress message knows. See worker.py.
    details: dict = field(default_factory=dict)  # More about a failure than its words, for whoever wants it.


def worker_command() -> tuple[str, list[str]]:
    """How to start the worker.

    The packaged app has a program of its own for it. ``sys.executable`` is ``CleanFrame.exe`` there, so running that
    would open a second window. From source it is the console interpreter: ``pythonw``, which the launcher uses,
    handles pipes differently.
    """
    if paths.frozen():
        return str(paths.app_dir() / "CleanFrameWorker.exe"), ["worker"]
    console = Path(sys.executable).with_name("python.exe")
    windowless = Path(sys.executable).name.lower() == "pythonw.exe" and console.exists()
    return str(console) if windowless else sys.executable, ["-m", "cleanframe.worker"]


def output_file() -> Path:
    return paths.logs_dir() / "worker-output.log"


def last_output(characters: int = 1500) -> str:
    try:
        return output_file().read_text("utf-8", "replace")[-characters:].strip()
    except OSError:
        return ""


class Engine(QObject):
    """Starts the worker, sends it jobs, and survives it crashing."""

    ready = Signal(dict)  # Hardware description.
    lost = Signal()
    broken = Signal(str)  # It cannot be started. The text is technical.

    def __init__(self) -> None:
        super().__init__()
        self._ids = itertools.count(1)
        self._jobs: dict[int, Job] = {}
        self._buffer = b""
        self._closing = False
        self._greeted = False  # Whether this worker has answered at all.
        self._killed = False  # Whether CleanFrame ended it.
        self._stopped: list[Job] = []  # Told that they were stopped when the next worker is there.
        self._early = 0  # How many in a row ended by themselves before their graphics card was ready.
        self.hardware: dict = {}
        self.process: QProcess | None = None
        self._start()

    def _start(self) -> None:
        self._buffer, self._greeted, self._killed = b"", False, False
        process = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUTF8", "1")
        process.setProcessEnvironment(env)
        # Whatever libraries print, and the reason if the worker cannot even start. One file per start.
        process.setStandardErrorFile(str(output_file()))
        process.readyReadStandardOutput.connect(self._read)
        process.finished.connect(self._ended)
        process.errorOccurred.connect(self._error)
        self.process = process
        process.start(*worker_command())
        self.request("hello", done=self._prepared, event=self._hello,
                     failed=lambda m, h: log.warning("Hardware check failed: %s %s", m, h))

    def _error(self, error) -> None:
        if error == QProcess.ProcessError.FailedToStart and not self._closing:
            text = f"{worker_command()[0]}: {self.process.errorString()}"
            log.error("The worker could not be started: %s", text)
            jobs, self._jobs = list(self._jobs.values()), {}
            QTimer.singleShot(0, lambda: self.broken.emit(text))  # Starting may fail before anyone can listen.
            for job in jobs:
                job.failed("The processing engine could not be started.", text)

    def busy(self) -> bool:
        return any(j.op not in ("hello", "encoders") for j in self._jobs.values())

    def stop(self) -> None:
        """End the worker, so that its files can be replaced. ``start`` begins a new one."""
        self._jobs, self._stopped = {}, []
        self.close()
        self.hardware = {}

    def start(self) -> None:
        if self.process and self.process.state() != QProcess.ProcessState.NotRunning:
            return
        self._closing = False
        self._start()

    def restart(self) -> None:
        self.stop()
        self.start()

    def _hello(self, reply: dict) -> None:
        """Comes twice if there is a graphics card: at once, and after its first use. That may show a problem."""
        self._greeted = True
        if self.hardware != reply["hardware"]:
            self.hardware = reply["hardware"]
            self.ready.emit(self.hardware)

    def _prepared(self, reply: dict) -> None:
        self._early = 0
        self._hello(reply)

    def request(self, op: str, *, done, failed, progress=None, cancelled=None, event=None, status=None,
                **data) -> Job:
        job = Job(next(self._ids), op, done, failed)
        if progress:
            job.progress = progress
        if cancelled:
            job.cancelled = cancelled
        if event:
            job.event = event
        if status:
            job.status = status
        if self.process.state() == QProcess.ProcessState.NotRunning:
            QTimer.singleShot(0, lambda: failed("The processing engine is not running.",
                                                "Open AI components to check or repair it, or restart CleanFrame."))
            return job
        self._jobs[job.id] = job
        self._write({"id": job.id, "op": op, **data})
        return job

    def control(self, op: str) -> None:
        """``cancel``, ``pause`` or ``resume`` the running job."""
        self._write({"op": op})
        if op == "cancel":
            running = [j for j in self._jobs.values() if j.op not in ("hello", "encoders")]
            # One GPU call can take a while. If it takes too long, end the process: finished work is on disk.
            QTimer.singleShot(12000, lambda: self._force_stop(running))

    def _force_stop(self, jobs: list[Job]) -> None:
        if any(j.id in self._jobs for j in jobs) and self.process:
            log.warning("The worker did not stop in time; restarting it")
            # The next job may start as soon as they know, and must not be given to a worker that is about to end.
            self._stopped = [j for j in jobs if self._jobs.pop(j.id, None)]
            self._killed = True
            self.process.kill()

    def _write(self, message: dict) -> None:
        if self.process and self.process.state() != QProcess.ProcessState.NotRunning:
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
                job.status(message)
                job.progress(message["stage"], message["fraction"])
            elif event == "event":
                job.event(message)
            elif event == "done":
                job.done(message)
            elif event == "cancelled":
                job.cancelled()
            else:
                job.details = message.get("details") or {}
                job.failed(message["message"], message.get("hint", ""))

    def _ended(self) -> None:
        if self._closing:
            return
        jobs, self._jobs = list(self._jobs.values()), {}
        stopped, self._stopped = self._stopped, []
        self.lost.emit()
        # The first use of a graphics card takes ten seconds. A worker that ends then has started before, so another one
        # may do better. But do not loop if it can never start, or always ends at the card.
        if not self._killed and any(j.op == "hello" for j in jobs):
            self._early += 1
        if not self._killed and (not self._greeted or self._early > 2):
            text = last_output() or f"It ended with code {self.process.exitCode()} and without a message."
            log.error("The worker ended while starting: %s", text)
            self.broken.emit(text)
        else:
            self._start()
        for job in stopped:
            job.cancelled()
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
