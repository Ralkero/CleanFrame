"""Decoding for the screen on its own thread, so scrubbing and playback never block the window."""

from __future__ import annotations

import threading
import time
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field

import cv2
import numpy as np
from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage

from ..errors import CleanFrameError
from ..media import FrameIndex, FrameReader, MediaInfo, YuvCodec
from ..media.color import planes, to_display_rgb
from ..pipeline.composite import Compositor

AHEAD = 4  # Frames prepared before they are due. Each holds one full-size picture.
PLAYBACK_WIDTH = 1600  # Larger video is shown reduced while it moves, and in full when it stops.


@dataclass
class Shown:
    """One frame ready to draw. ``cleaned`` is None when there is no result for it."""

    index: int
    original: QImage
    cleaned: QImage | None
    done: list[str] = field(default_factory=list)  # Areas repaired on this frame.
    pending: list[str] = field(default_factory=list)  # Areas that still show the original here.


def _image(rgb: np.ndarray, limit: int | None) -> QImage:
    if limit and rgb.shape[1] > limit:
        rgb = cv2.resize(rgb, (limit, round(rgb.shape[0] * limit / rgb.shape[1])), interpolation=cv2.INTER_AREA)
    h, w = rgb.shape[:2]
    return QImage(rgb.data, w, h, w * 3, QImage.Format.Format_RGB888).convertToFormat(QImage.Format.Format_RGB32)


class Player(QThread):
    shown = Signal(object)
    failed = Signal(str)
    stopped = Signal()  # Playback reached the end by itself.

    def __init__(self) -> None:
        super().__init__()
        self._wake = threading.Condition()
        self._request: tuple | None = None
        self._media: tuple[MediaInfo, FrameIndex] | None = None
        self._compositor: Compositor | None = None
        self._pending = 0  # Frames sent to the window that it has not drawn yet.
        self._quit = False
        self.start()

    # -- called from the window
    def open(self, info: MediaInfo, index: FrameIndex) -> None:
        self._ask(("open", info, index))

    def show_frame(self, i: int) -> None:
        self._ask(("seek", i))

    def play(self, start: int, stop: int, speed: float, loop: bool = False) -> None:
        self._ask(("play", start, stop, speed, loop))

    def set_compositor(self, compositor: Compositor | None) -> None:
        """Results to blend in. Takes effect with the next frame."""
        with self._wake:
            self._compositor = compositor

    def drawn(self) -> None:
        with self._wake:
            self._pending = max(0, self._pending - 1)

    def close(self) -> None:
        with self._wake:
            self._quit = True
            self._wake.notify_all()
        self.wait(5000)

    def _ask(self, request: tuple) -> None:
        with self._wake:
            # Opening must never be skipped by a later seek.
            if self._request and self._request[0] == "open" and request[0] == "seek":
                self._request = (*self._request[:3], request[1])
            else:
                self._request = request
            self._wake.notify_all()

    # -- thread
    def run(self) -> None:
        reader: FrameReader | None = None
        while True:
            with self._wake:
                while not self._request and not self._quit:
                    self._wake.wait()
                if self._quit:
                    break
                request, self._request = self._request, None
            try:
                if request[0] == "open":
                    if reader:
                        reader.close()
                    reader = FrameReader(request[1], request[2])
                    self._show(reader, request[3] if len(request) > 3 else 0)
                elif reader and request[0] == "seek":
                    self._show(reader, request[1])
                elif reader:
                    self._play(reader, *request[1:])
            except CleanFrameError as exc:
                self.failed.emit(exc.full_text())
        if reader:
            reader.close()

    def _show(self, reader: FrameReader, i: int) -> None:
        self._send(self._prepare(i, reader.frame(i), None))

    def _prepare(self, i: int, frame, limit: int | None) -> Shown:
        with self._wake:
            compositor = self._compositor
        rgb = to_display_rgb(frame)
        cleaned, done, pending = None, [], []
        if compositor is not None:
            result = compositor.apply(frame, i)
            done, pending = result.done, result.pending
            if result.changed:
                codec, yuv, copy = YuvCodec.for_frame(result.frame), planes(result.frame), rgb.copy()
                for r in result.changed:
                    area = codec.crop_rgb(yuv, r.x, r.y, r.w, r.h)
                    copy[r.slices] = np.rint(area * 255).astype(np.uint8)
                cleaned = _image(copy, limit)
        return Shown(i, _image(rgb, limit), cleaned, done, pending)

    def _send(self, shown: Shown) -> None:
        with self._wake:
            self._pending += 1
        self.shown.emit(shown)

    def _play(self, reader: FrameReader, start: int, stop: int, speed: float, loop: bool) -> None:
        """Frames are prepared a few ahead on two threads, since blending 4K takes longer than one frame lasts."""
        index = reader.index
        ahead: deque[tuple[float, Future]] = deque()

        def show_next() -> bool:
            """False if something else was asked for meanwhile."""
            due, ready = ahead.popleft()
            shown = ready.result()
            with self._wake:
                if self._wake.wait_for(lambda: self._request or self._quit, max(0, due - time.perf_counter())):
                    return False
                busy = self._pending > 2
            if not busy:
                self._send(shown)
            return True

        with ThreadPoolExecutor(2) as pool:
            while True:
                origin = time.perf_counter() + AHEAD * 0.03 - index.time(start) / speed
                for i, frame in reader.frames(start, stop):
                    due = origin + index.time(i) / speed
                    late = time.perf_counter() - due
                    with self._wake:
                        if self._request or self._quit:
                            return
                    if late > 0:  # Falling behind: skip drawing rather than slow the video down.
                        if late > 1.0:  # Decoding itself cannot keep up; carry on from here instead of skipping all.
                            origin += late
                        continue
                    ahead.append((due, pool.submit(self._prepare, i, frame, PLAYBACK_WIDTH)))
                    if len(ahead) >= AHEAD and not show_next():
                        return
                while ahead:
                    if not show_next():
                        return
                if not loop:
                    break
        self._show(reader, stop - 1)
        self.stopped.emit()
