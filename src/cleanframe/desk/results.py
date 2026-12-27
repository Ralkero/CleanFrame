"""Matching the project with the finished results on disk, off the window's thread."""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np
from PySide6.QtCore import QThread, Signal

from ..errors import CleanFrameError
from ..masks import StaticMask
from ..pipeline.composite import Compositor
from ..pipeline.resolve import AreaState, Resolution, policy, runs_of
from ..pipeline.shape import ShapeCache
from ..pipeline.store import Library
from ..project import Project

log = logging.getLogger(__name__)
NOTHING, PART, FULL = 1, 2, 3  # Coverage of a frame. 0 means that nothing has to be repaired there.


@dataclass
class Found:
    """What is finished, as of one version of the project."""

    compositor: Compositor | None = None
    areas: dict[str, AreaState] = field(default_factory=dict)
    recipes: set[str] = field(default_factory=set)
    overall: np.ndarray = None  # Coverage per frame.
    coverage: list[tuple[int, int, int]] = field(default_factory=list)  # The same as (start, stop, level).
    by_area: dict[str, list[tuple[int, int, int]]] = field(default_factory=dict)
    error: str = ""
    number: int = 0  # Which question this answers.
    stood_in: list[dict] = field(default_factory=list)  # See ``Resolution.stood_in``. Read from the results.
    kept_out: dict[str, list[int]] = field(default_factory=dict)  # See ``Resolution.kept_out``.

    def missing(self, start: int, stop: int) -> list[str]:
        """Names of the active areas that are not finished between these frames."""
        return [a.name for a in self.areas.values() if a.enabled
                and not a.ready[max(start, a.start) : min(stop, a.stop)].all()]

    def missing_of(self, start: int, stop: int, areas: list[str]) -> bool:
        """Whether one of these areas is not finished between these frames, where it is active."""
        for key in areas:
            a = self.areas.get(key)
            if a is None or not a.ready[max(start, a.start) : min(stop, a.stop)].all():
                return True
        return False


def levels(flags: np.ndarray) -> list[tuple[int, int, int]]:
    return [(a, b, level) for level in (NOTHING, PART, FULL) for a, b in runs_of(flags == level)]


class Results(QThread):
    """Only the newest question matters; older ones that have not been started are dropped."""

    found = Signal(object)
    damaged = Signal(str)  # A file that could not be read while showing it.

    def __init__(self) -> None:
        super().__init__()
        self._wake = threading.Condition()
        self._question: tuple | None = None
        self._quit = False
        self._copies: dict[int, tuple] = {}
        self._shapes = ShapeCache()
        self.bad: set[Path] = set()
        self.busy = False
        self.asked = 0
        self.start()

    def copy(self, project: Project) -> Project:
        """The project as it is now. Painting changes bitmaps in place, so each version is copied once."""
        doc = project.document
        self._copies = {x.stamp: self._copies.get(x.stamp, None) for x in doc.layers}
        layers: list[StaticMask] = []
        for x in doc.layers:
            if self._copies[x.stamp] is None:
                self._copies[x.stamp] = x.bitmap.copy(), None if x.protect is None else x.protect.copy()
            bitmap, protect = self._copies[x.stamp]
            layers.append(replace(x, bitmap=bitmap, protect=protect))
        document = object.__new__(type(doc))
        document.__dict__.update(doc.__dict__, layers=layers)
        return replace(project, document=document, previews=list(project.previews))

    def ask(self, project: Project, autosave: Path | None = None) -> int:
        """Look up results for a project, and keep a recovery copy of it at ``autosave``. Returns the question's
        number."""
        with self._wake:
            if autosave is None and self._question:
                autosave = self._question[1]  # A copy that is still to be made must not be forgotten.
            self.asked += 1
            self._question = self.copy(project), autosave, self.asked
            self.busy = True
            self._wake.notify_all()
            return self.asked

    def close(self) -> None:
        with self._wake:
            self._quit = True
            self._wake.notify_all()
        self.wait(10000)

    def run(self) -> None:
        while True:
            with self._wake:
                self._wake.wait_for(lambda: self._question or self._quit)
                if not self._question:
                    return
                (project, autosave, number), self._question = self._question, None
            try:
                answer = self._look(project)
            except CleanFrameError as exc:
                answer = Found(error=exc.full_text())
            except OSError as exc:
                log.warning("Results could not be read", exc_info=True)
                answer = Found(error=f"Finished results could not be read.\n\n{exc}")
            answer.number = number
            self.found.emit(answer)
            if autosave:
                try:
                    project._write(autosave)
                except OSError:
                    log.warning("The recovery copy could not be written", exc_info=True)
            with self._wake:
                self.busy = self._question is not None

    def _look(self, project: Project) -> Found:
        total = project.document.n_frames
        match = Resolution(project.document, project.defaults(), total, project.source["fingerprint"], Library(),
                           self._shapes, project_id=project.id, bad=set(self.bad),
                           **policy(project.process))
        out = Found(Compositor(match.pieces, on_damage=self._on_damage), {a.id: a for a in match.areas()},
                    match.recipes())
        need, have, some = np.zeros(total, np.int16), np.zeros(total, np.int16), np.zeros(total, bool)
        for a in out.areas.values():
            flags = np.zeros(total, np.uint8)
            flags[a.start : a.stop] = NOTHING
            flags[a.some] = PART
            flags[a.ready] = FULL
            out.by_area[a.id] = levels(flags)
            if a.enabled:
                need[a.start : a.stop] += 1
                have += a.ready
                some |= a.some
        out.overall = np.where(need == 0, 0, np.where(~some, NOTHING, np.where(have < need, PART, FULL)))
        out.coverage = levels(out.overall)
        out.stood_in = match.stood_in()
        out.kept_out = match.kept_out()
        return out

    def _on_damage(self, path: Path) -> None:
        if path not in self.bad:
            self.bad.add(path)
            self.damaged.emit(str(path))
