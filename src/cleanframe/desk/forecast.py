"""How much work the waiting jobs are, worked out on a thread of its own. No Qt except the signal."""

from __future__ import annotations

import logging
import threading
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, Signal

from ..backends.registry import BACKENDS
from ..errors import CleanFrameError
from ..pipeline.course import render_kind
from ..pipeline.resolve import Resolution
from ..pipeline.shape import ShapeCache
from ..pipeline.speeds import Speeds
from ..pipeline.store import Library
from ..project import Project

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Load:
    """``frames`` count once for each area."""

    frames: int = 0  # To make.
    ready: int = 0  # Finished already.
    seconds: float | None = None  # None if this computer has not done the like before.


@dataclass(frozen=True)
class Ask:
    id: str
    version: tuple
    file: Path
    kind: str
    ranges: tuple
    areas: tuple | None = None
    force: bool = False
    clean: bool = True
    codec: str = ""


def workload(ask: Ask, devices: Iterable[str], speeds: Speeds, shapes: ShapeCache | None = None) -> Load:
    project = Project.load(ask.file)
    todo = ready = 0
    seconds: float | None = 0.0

    def more(each: float | None, frames: int) -> None:
        nonlocal seconds
        if frames and seconds is not None:
            seconds = None if each is None else seconds + each * frames

    if ask.clean:
        match = Resolution(project.document, project.defaults(), project.document.n_frames,
                           project.source["fingerprint"], Library(), shapes or ShapeCache(), project_id=project.id,
                           strict=project.process.strict_input)
        for p in match.active():
            if ask.areas is not None and p.area.id not in ask.areas:
                continue
            wanted = np.zeros(match.total, bool)
            for a, b in ask.ranges:
                wanted[max(a, p.area.start) : max(0, min(b, p.area.stop))] = True
            have = 0 if ask.force else int((wanted & p.ready).sum())
            left, r = int(wanted.sum()) - have, p.region.rect
            todo, ready = todo + left, ready + have
            engine = BACKENDS[p.settings.backend]
            device = "cuda" if "cuda" in devices and "cuda" in engine.devices and project.process.device != "cpu" \
                else "cpu"
            kind, crop = render_kind(p.settings.backend, device), r.w * r.h
            scale = (p.sizing or {}).get("scale") or speeds.scale(kind, crop)
            more(speeds.seconds(kind, crop * scale * scale), left)
    if ask.kind == "export":
        frames, pixels, e = sum(b - a for a, b in ask.ranges), project.size[0] * project.size[1], project.export
        more(speeds.seconds(f"export {e.encoder or ask.codec} {e.quality}", pixels), frames)
        check = speeds.seconds(f"check {ask.codec}", pixels)
        if check is not None:  # A small part, so it is not worth saying nothing for.
            more(check, frames)
    return Load(todo, ready, seconds)


class Forecast(QObject):
    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._wake = threading.Condition()
        self._asked: list[Ask] = []
        self._known: dict[str, tuple[tuple, Load]] = {}
        self._devices: tuple = ()
        self._quit, self._thread, self.idle = False, None, True

    def want(self, asks: list[Ask], devices: Iterable[str]) -> None:
        with self._wake:
            ids = {a.id for a in asks}
            self._known = {k: v for k, v in self._known.items() if k in ids}
            self._devices = tuple(devices)
            self._asked = [a for a in asks if self._known.get(a.id, (None,))[0] != a.version]
            if self._asked:
                self.idle = False
                if self._thread is None:
                    self._thread = threading.Thread(target=self._run, name="forecast", daemon=True)
                    self._thread.start()
                self._wake.notify_all()

    def of(self, task_id: str) -> Load | None:
        with self._wake:
            known = self._known.get(task_id)
            return known[1] if known else None

    def close(self) -> None:
        with self._wake:
            self._quit, self._asked = True, []
            self._wake.notify_all()
        if self._thread:
            self._thread.join(10)

    def _run(self) -> None:
        speeds, shapes = Speeds(), ShapeCache()
        while True:
            with self._wake:
                self.idle = not self._asked
                self._wake.wait_for(lambda: self._asked or self._quit)
                if self._quit:
                    return
                ask, devices = self._asked.pop(0), self._devices
            try:
                load = workload(ask, devices, speeds, shapes)
            except (CleanFrameError, OSError, KeyError, ValueError):
                log.info("No forecast for a job", exc_info=True)
                load = Load()
            with self._wake:
                self._known[ask.id] = ask.version, load
                if not self._quit:
                    self.changed.emit()
