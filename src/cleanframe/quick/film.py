"""Small pictures of the video for the timeline, made on a thread of their own."""

from __future__ import annotations

import logging
import threading
from bisect import bisect_left, insort
from collections import OrderedDict

import numpy as np
from PySide6.QtCore import QObject, QThread, Signal
from PySide6.QtGui import QImage

from ..errors import CleanFrameError
from ..media import FrameIndex, FrameReader, MediaInfo
from ..media.color import shrunk_rgb

log = logging.getLogger(__name__)
HEIGHT = 96  # Of each picture, in pixels.
BUDGET = 48 << 20  # Bytes for all of them.


class Film(QObject):
    """``want`` says which frames are needed now, best first. A new list replaces the old one, so nothing is made for a
    place that is no longer on screen."""

    made = Signal()  # Some pictures arrived. Sent at most every ``PATIENCE`` milliseconds while more are coming.
    PATIENCE = 60

    def __init__(self) -> None:
        super().__init__()
        self._wake = threading.Condition()
        self._media: tuple[MediaInfo, FrameIndex] | None = None
        self._wanted: list[int] = []
        self._cache: OrderedDict[int, QImage] = OrderedDict()
        self._have: list[int] = []  # Its frames in order.
        self._broken: set[int] = set()
        self._bytes, self._quit, self._idle = 0, False, True
        self.calm = False  # Leave the processor to playback: make one picture now and then.
        self.count = 0  # Pictures made since the start.
        self._thread = threading.Thread(target=self._run, name="film", daemon=True)
        self._thread.start()

    # -- called from the window
    def open(self, info: MediaInfo | None, index: FrameIndex | None) -> None:
        with self._wake:
            self._media = (info, index) if info else None
            self._wanted, self._have, self._bytes = [], [], 0
            self._cache.clear()
            self._broken.clear()
            self._wake.notify_all()

    def want(self, frames: list[int]) -> None:
        with self._wake:
            self._wanted = [f for f in frames if f not in self._cache and f not in self._broken]
            if self._wanted:
                self._idle = False
                self._wake.notify_all()

    def picture(self, frame: int) -> QImage | None:
        with self._wake:
            image = self._cache.get(frame)
            if image is not None:
                self._cache.move_to_end(frame)
            return image

    def nearest(self, frame: int) -> QImage | None:
        """Any picture that is close, to show while the right one is being made."""
        with self._wake:
            if not self._have:
                return None
            n = bisect_left(self._have, frame)
            near = min(self._have[max(0, n - 1) : n + 1], key=lambda f: abs(f - frame))
            return self._cache[near]

    def broken(self, frame: int) -> bool:
        return frame in self._broken

    def busy(self) -> bool:
        return not self._idle

    def close(self) -> None:
        with self._wake:
            self._quit = True
            self._wanted = []
            self._wake.notify_all()
        self._thread.join(5)

    # -- thread
    def _run(self) -> None:
        reader, media, told = None, None, 0.0
        from time import monotonic

        def called() -> bool:
            return bool(self._quit or self._media is not media or self._wanted)

        while True:
            with self._wake:
                if not self._wanted and not self._idle:
                    self._idle = True
                    self.made.emit()
                self._wake.wait_for(called)
                if self._quit:
                    break
                if self._media is not media:
                    media = self._media
                    if reader:
                        reader.close()
                    reader = FrameReader(*media, 2) if media else None
                    continue
                if self.calm and self._wake.wait_for(lambda: self._quit or not self.calm, 0.12):
                    continue
                if not self._wanted:
                    continue
                frame = self._wanted.pop(0)
            image = self._make(reader, media[0], frame)
            with self._wake:
                if self._media is not media:
                    continue
                if image is None:
                    self._broken.add(frame)
                elif frame not in self._cache:
                    self._cache[frame] = image
                    insort(self._have, frame)
                    self._bytes += image.sizeInBytes()
                    self.count += 1
                    while self._bytes > BUDGET:
                        old, gone = self._cache.popitem(last=False)
                        self._have.pop(bisect_left(self._have, old))
                        self._bytes -= gone.sizeInBytes()
            if monotonic() - told > self.PATIENCE / 1000:
                told = monotonic()
                self.made.emit()
        if reader:
            reader.close()

    @staticmethod
    def _make(reader: FrameReader, info: MediaInfo, frame: int) -> QImage | None:
        try:
            return small(reader.frame(frame), info, HEIGHT)
        except (CleanFrameError, OSError, ValueError):
            log.info("Frame %d has no small picture", frame, exc_info=True)
            return None


def small(frame, info: MediaInfo, height: int) -> QImage:
    """Upright and with square pixels."""
    w, h = info.display_size
    size = max(2, round(height * w / h)), height
    turned = size[::-1] if info.rotation % 180 else size
    rgb = shrunk_rgb(frame, turned[0], turned[1])
    if info.rotation:
        rgb = np.rot90(rgb, info.rotation // 90)
    rgb = np.ascontiguousarray(rgb)
    # 32 bits for each pixel draw faster than 24.
    return QImage(rgb.data, rgb.shape[1], rgb.shape[0], rgb.strides[0], QImage.Format.Format_RGB888).convertToFormat(
        QImage.Format.Format_RGB32)


class Reading(QThread):
    """One full-size frame, for saving or copying it."""

    ready = Signal(object)
    failed = Signal(str)

    def __init__(self, info: MediaInfo, index: FrameIndex, frame: int, compositor) -> None:
        super().__init__()
        self.args = info, index, frame, compositor

    def run(self) -> None:
        from ..media.color import to_display_rgb

        info, index, frame, compositor = self.args
        try:
            with FrameReader(info, index, 4) as reader:
                picture = reader.frame(frame)
                if compositor:
                    picture = compositor.apply(picture, frame).frame
                rgb = np.rot90(to_display_rgb(picture), info.rotation // 90)
            rgb = np.ascontiguousarray(rgb)
            image = QImage(rgb.data, rgb.shape[1], rgb.shape[0], rgb.strides[0], QImage.Format.Format_RGB888).copy()
            if info.sar[0] != info.sar[1]:
                image = image.scaled(*info.display_size)
            self.ready.emit(image)
        except CleanFrameError as exc:
            self.failed.emit(exc.full_text())
