"""Makes the waveform for the timeline on a thread of its own, the visible part first."""

from __future__ import annotations

import logging
import threading
from time import monotonic

from PySide6.QtCore import QObject, Signal

from ..errors import CleanFrameError
from ..media import FrameIndex, MediaInfo
from ..media import waveform as store
from ..media.waveform import Maker, Waveform

log = logging.getLogger(__name__)


class Waves(QObject):
    made = Signal()  # There is more to draw.
    PATIENCE = 0.1  # Seconds between two of those.

    def __init__(self) -> None:
        super().__init__()
        self._wake = threading.Condition()
        self._what: tuple[MediaInfo, FrameIndex, int] | None = None
        self._span = (0.0, 0.0)
        self._quit = False
        self.wave: Waveform | None = None
        self.on = True  # Whether anybody looks at it.
        self.calm = False  # While something plays, only what is visible is made, and slowly.
        self.failed = False
        self.idle = True
        self.parts = 0  # Made since the start, for tests and measuring.
        self._thread = threading.Thread(target=self._run, name="waveform", daemon=True)
        self._thread.start()

    # -- called from the window
    def open(self, info: MediaInfo | None, index: FrameIndex | None, track: int | None) -> None:
        with self._wake:
            self._what = None if info is None or track is None else (info, index, track)
            self.wave, self.failed = None, False
            self.idle = self._what is None
            self._wake.notify_all()
        self.made.emit()

    def want(self, begin: float, end: float) -> None:
        with self._wake:
            self._span = begin, end
            self._wake.notify_all()

    def switch(self, on: bool) -> None:
        with self._wake:
            self.on = on
            self._wake.notify_all()

    def rest(self, calm: bool) -> None:
        with self._wake:
            self.calm = calm
            self._wake.notify_all()

    def close(self) -> None:
        with self._wake:
            self._quit = True
            self._wake.notify_all()
        self._thread.join(10)

    # -- thread
    def _next(self, wave: Waveform) -> int | None:
        """What is on screen from left to right, then what comes after it, then the rest."""
        begin, end = self._span
        if seen := wave.missing(begin, end):
            return seen[0]
        if self.calm:
            return None
        rest = wave.missing(begin, wave.duration) or wave.missing(0.0, wave.duration)
        return rest[0] if rest else None

    def _run(self) -> None:
        what, wave, maker, path, new, told = None, None, None, None, False, 0.0

        def leave() -> None:
            nonlocal maker, new
            if maker:
                maker.close()
                maker = None
            if wave is not None and new:
                store.save(path, wave)
                new = False

        while True:
            with self._wake:
                self._wake.wait_for(lambda w=what, v=wave: self._quit or self._what is not w or (
                    self.on and w is not None and not self.failed and (v is None or self._next(v) is not None)))
                if self._quit:
                    break
                if self._what is not what:
                    current, what = what, self._what
                    if current is not None:
                        leave()
                    wave = None
                    continue
                if wave is not None and self.calm and self._wake.wait_for(
                        lambda w=what: self._quit or self._what is not w or not self.calm, 0.1):
                    continue
                part = self._next(wave) if wave is not None else None
            try:
                if wave is None:
                    info, index, track = what
                    path = store.place(info, track)
                    wave = store.load(path, index.duration) or Waveform(index.duration)
                    with self._wake:
                        if self._what is what:
                            self.wave = wave
                    self.made.emit()
                elif part is not None:
                    if maker is None:
                        maker = Maker(*what, wave)
                    maker.make(part)
                    self.parts += 1
                    new = True
                    if monotonic() - told > self.PATIENCE:
                        told = monotonic()
                        self.made.emit()
                if wave.done.all():
                    leave()
                    self.idle = True
                    self.made.emit()
            except (CleanFrameError, OSError, ValueError, MemoryError):
                log.warning("The waveform cannot be made", exc_info=True)
                leave()
                self.failed = self.idle = True
                self.made.emit()
        leave()
