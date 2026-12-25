"""Installing AI components in the background, and switching the worker over to a new engine."""

from __future__ import annotations

import logging
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QThread, Signal

from ..about import file_size
from ..components import runtimes
from ..desk.engine import Engine
from ..errors import Cancelled, CleanFrameError
from ..models import CATALOG
from ..models import install as install_model

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Step:
    kind: str  # "engine", "model", "repair" or "move".
    name: str = ""
    folder: Path | None = None

    @property
    def download(self) -> int:
        if self.kind == "engine":
            return runtimes.catalog()[self.name].download_size
        return CATALOG[self.name].size if self.kind == "model" else 0

    @property
    def on_disk(self) -> int:
        """What remains when it is done."""
        return runtimes.catalog()[self.name].installed_size if self.kind == "engine" else self.download

    @property
    def work(self) -> int:
        return self.download + (self.on_disk if self.kind == "engine" else 0)

    @property
    def space(self) -> int:
        return runtimes.catalog()[self.name].space_needed if self.kind == "engine" else self.download


def duration(seconds: float) -> str:
    if seconds < 90:
        return f"about {max(5, round(seconds / 5) * 5)} seconds"
    return f"about {round(seconds / 60)} minutes"


class Installer(QThread):
    """Works through ``steps``. Stopping keeps what was downloaded, so the same steps continue from there."""

    progress = Signal(str, float)  # What is going on, with speed and time left, and 0..1.
    failed = Signal(str, str)
    stopped = Signal()
    done = Signal()

    def __init__(self, steps: list[Step]) -> None:
        super().__init__()
        self.steps = steps
        self._cancel = False
        self._recent: deque[tuple[float, int]] = deque()  # Bytes downloaded lately.
        self._shown = 0.0

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        try:
            for n, step in enumerate(self.steps):
                self._run(n, step)
        except Cancelled:
            self.stopped.emit()
        except CleanFrameError as exc:
            log.warning("Not installed: %s", exc)
            self.failed.emit(str(exc), exc.hint)
        except Exception as exc:
            log.exception("Installing failed")
            self.failed.emit("Something unexpected went wrong.", f"{type(exc).__name__}: {exc}")
        else:
            self.done.emit()

    def _run(self, n: int, step: Step) -> None:
        total_work = sum(s.work for s in self.steps)
        before = sum(s.work for s in self.steps[:n])
        left_after = sum(s.download for s in self.steps[n + 1 :])
        fetched, last = 0, 0

        def progress(what: str, done: int, total: int) -> None:
            nonlocal fetched, last
            if self._cancel:
                raise Cancelled
            new, last, now = done - last, done, time.monotonic()
            loading = what.startswith("Downloading")
            if loading:
                fetched += new
                if 0 < new <= 4 << 20:  # Larger steps were on disk already.
                    self._recent.append((now, new))
            while self._recent and now - self._recent[0][0] > 8:
                self._recent.popleft()
            if now - self._shown < 0.1 and done < total:
                return
            self._shown = now
            left = max(0, step.download - fetched) + left_after
            text = what
            if loading and left and self._recent and now - self._recent[0][0] > 1:
                speed = sum(b for _, b in self._recent) / (now - self._recent[0][0])
                text += f"  ·  {file_size(speed)}/s  ·  {file_size(left)} left, {duration(left / speed)}"
            fraction = (before + done) / total_work if total_work else done / max(total, 1)
            self.progress.emit(text, min(1.0, fraction))

        if step.kind == "engine":
            runtimes.install(step.name, progress)
        elif step.kind == "model":
            install_model(step.name, progress)
        elif step.kind == "repair":
            runtimes.repair(step.folder, runtimes.check(step.folder, progress), progress)
        elif step.kind == "move":
            runtimes.move(step.folder, progress)


class Switch(QObject):
    """Starts the worker with an engine and really tries it. Goes back to the one before if it does not work."""

    progress = Signal(str)
    done = Signal(dict, str)  # Result of the self test, and what is wrong or an empty text.

    def __init__(self, engine: Engine, folder: Path | None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.engine, self.folder = engine, folder
        self.before = runtimes.active()
        self._finished = False

    def start(self) -> None:
        if runtimes.managed():
            runtimes.choose(self.folder)
        self.engine.ready.connect(self._started)
        self.engine.broken.connect(self._broken)
        self.progress.emit("Starting the AI engine. The first time, this can take a minute…")
        self.engine.restart()

    def _started(self, hardware: dict) -> None:
        if hardware.get("problem"):
            return self._finish({}, hardware["problem"])
        self.progress.emit("Trying the AI models…")
        self.engine.request("self_test", done=self._tested, failed=lambda m, h: self._finish({}, f"{m} {h}"),
                            cancelled=lambda: self._finish({}, "The test was stopped."),
                            progress=lambda stage, _f: self.progress.emit(f"{stage}…"))

    def _tested(self, reply: dict) -> None:
        result = reply["result"]
        bad = [f"{name}: {e['problem']}" for name, e in result["engines"].items() if e["installed"] and not e["ok"]]
        expected = next((r.device for r in runtimes.catalog().values()
                         if self.folder and r.folder == self.folder.name), result["device"])
        if result["device"] != expected:
            bad.insert(0, "The engine started, but it cannot use the graphics card. Installing the newest driver from "
                          "AMD's website may help.")
        self._finish(result, "\n".join(bad))

    def _broken(self, text: str) -> None:
        self._finish({}, text)

    def _finish(self, result: dict, problem: str) -> None:
        if self._finished:
            return
        self._finished = True
        self.engine.ready.disconnect(self._started)
        self.engine.broken.disconnect(self._broken)
        if problem:
            log.warning("The AI engine does not work as it should: %s", problem)
            if self.before and self.before != self.folder and runtimes.managed():
                runtimes.choose(self.before)
                self.engine.restart()
                problem += "\n\nThe AI engine that was used before is in use again."
        elif runtimes.managed():
            runtimes.remove_replaced()
        self.done.emit(result, problem)

