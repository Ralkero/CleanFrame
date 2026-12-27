"""Where the shots of the video begin, for the timeline.

The reconstruction looks for hard cuts anyway and keeps what it found beside the results, see pipeline/scenes.py. The
same scores are used here, so whatever a preview has examined shows up for nothing. The rest of a video is only
examined when the user asks for it, because all of its frames have to be decoded, and never twice.
"""

from __future__ import annotations

import logging
import os
import threading
from bisect import bisect_right
from time import monotonic

import numpy as np
from PySide6.QtCore import Property, QObject, Signal, Slot

from ..errors import CleanFrameError
from ..media import FrameIndex, FrameReader, MediaInfo
from ..pipeline.scenes import Scenes, walk
from ..pipeline.store import Library

log = logging.getLogger(__name__)
KEEP = 5.0  # Seconds between writing down what was found.


class Stopped(Exception):
    pass


class Cuts(QObject):
    made = Signal()  # The cuts, or how far the search is.
    _over = Signal(bool)

    def __init__(self, studio) -> None:
        super().__init__()
        self.s = studio
        self.cuts: list[int] = []
        self.known = np.zeros(0, bool)  # Which frames were examined.
        self.failed = ""
        self._wake = threading.Condition()
        self._what: tuple[MediaInfo, FrameIndex] | None = None
        self._read = self._search = self._calm = self._quit = False
        self.idle = True
        self._thread = threading.Thread(target=self._run, name="scene cuts", daemon=True)
        self._thread.start()
        self._over.connect(self._told)

    # -- called from the window
    def open(self, info: MediaInfo | None, index: FrameIndex | None) -> None:
        with self._wake:
            self._what = None if info is None else (info, index)
            self.cuts, self.known, self.failed = [], np.zeros(0 if index is None else len(index), bool), ""
            self._search, self._read = False, info is not None
            self.idle = info is None
            self._wake.notify_all()
        self.made.emit()

    def look_again(self) -> None:
        """A job may have examined more."""
        with self._wake:
            if self._what is not None and not self._search:
                self._read, self.idle = True, False
                self._wake.notify_all()

    def rest(self, calm: bool) -> None:
        """Playing needs the decoder more."""
        with self._wake:
            self._calm = calm
            self._wake.notify_all()

    @Slot()
    def find(self) -> None:
        """Examine what is left of the video."""
        with self._wake:
            if self._what is None or self.done:
                return
            self._search, self.idle, self.failed = True, False, ""
            self._wake.notify_all()
        self.made.emit()

    @Slot()
    def stop(self) -> None:
        with self._wake:
            self._search = False
            self._wake.notify_all()
        self.made.emit()

    def close(self) -> None:
        with self._wake:
            self._quit = True
            self._wake.notify_all()
        self._thread.join(10)

    @property
    def done(self) -> bool:
        return bool(len(self.known)) and bool(self.known.all())

    def scene(self, frame: int) -> tuple[int, int, bool]:
        """The shot around a frame, and whether everything in it was examined."""
        k = bisect_right(self.cuts, frame)
        a = self.cuts[k - 1] if k else 0
        b = self.cuts[k] if k < len(self.cuts) else len(self.known)
        return a, b, bool(self.known[a:b].all())

    def _told(self, whole: bool) -> None:
        """The search is over."""
        if self.failed:
            self.s.say(f"The search for scene cuts stopped. {self.failed}", kind="warn")
        elif whole:
            n = len(self.cuts)
            self.s.say("No scene cuts were found: the video is one shot, or its scenes blend into each other."
                       if not n else f"Found {n:,} scene cut{'' if n == 1 else 's'}.", kind="done",
                       **({"action": "scene.next", "button": "Next scene"} if n else {}))

    # -- thread
    def _publish(self, what, scenes: Scenes) -> None:
        known = np.ones(scenes.total, bool)
        for a, b in scenes.unknown(0, scenes.total):
            known[a:b] = False
        cuts = scenes.cuts()
        with self._wake:
            if self._what is what:
                self.cuts, self.known = cuts, known
        self.made.emit()

    def _run(self) -> None:
        reader, what = None, None
        while True:
            with self._wake:
                self._wake.wait_for(lambda w=what: self._quit or self._read or self._search or self._what is not w)
                if self._quit:
                    break
                if self._what is not what:
                    what = self._what
                    if reader:
                        reader.close()
                        reader = None
                    continue
                search, self._read = self._search, False
            whole = False
            try:
                info, index = what
                scenes = Scenes(Library().video(info.fingerprint), len(index))
                self._publish(what, scenes)
                if search:
                    if reader is None:  # A part of the processor, so that the window and a render keep theirs.
                        reader = FrameReader(info, index, threads=max(2, (os.cpu_count() or 4) // 4))
                    self._examine(what, reader, scenes)
                    whole = True
            except Stopped:
                pass
            except (CleanFrameError, OSError, ValueError, MemoryError) as exc:
                log.warning("Scene cuts could not be found", exc_info=True)
                self.failed = str(exc) if isinstance(exc, CleanFrameError) else (
                    "The results folder or the video could not be read.")
                whole = search
            with self._wake:
                if self._what is what and not self._read:
                    ended, self._search = search and self._search, False
                    self.idle = True
                else:
                    ended = False
            self.made.emit()
            if ended:
                self._over.emit(whole)
        if reader:
            reader.close()

    def _wait(self, what) -> None:
        """Hold on while something plays. Ends the search if nobody wants it any more."""
        with self._wake:
            self._wake.wait_for(lambda: self._quit or not self._search or self._what is not what or not self._calm)
            if self._quit or not self._search or self._what is not what:
                raise Stopped

    def _examine(self, what, reader: FrameReader, scenes: Scenes) -> None:
        for a, b in scenes.unknown(0, scenes.total):
            scores, first, kept = np.zeros(b - a, np.float32), a, monotonic()
            now = a
            try:
                for i, score in walk(reader, a, b):
                    scores[i - a], now = score, i + 1
                    self._wait(what)
                    if monotonic() - kept > KEEP:
                        scenes.record(first, scores[first - a : now - a])
                        self._publish(what, scenes)
                        first, kept = now, monotonic()
                now = b
            finally:
                if now > first:
                    scenes.record(first, scores[first - a : now - a])
                    self._publish(what, scenes)

    # -- for QML
    share = Property(float, lambda s: float(s.known.mean()) if len(s.known) else 0.0, notify=made)
    searching = Property(bool, lambda s: s._search, notify=made)
    number = Property(int, lambda s: len(s.cuts), notify=made)
    text = Property(str, lambda s: f"Finding cuts, {s.share:.0%}" if s._search else "", notify=made)
