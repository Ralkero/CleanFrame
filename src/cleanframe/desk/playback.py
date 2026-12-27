"""Decoding on a thread of its own, and showing every frame at its time.

Subclasses turn a decoded frame into what their window draws (``prepare``). Times always come from the video's own
timestamps, counted from one starting moment, so neither rounding nor late frames add up.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor

from PySide6.QtCore import QThread, Signal

from ..errors import CleanFrameError
from ..media import FrameIndex, FrameReader, MediaInfo
from ..pipeline.composite import Compositor
from .sound import Clock, Plan, Sound


class Player(QThread):
    AHEAD = 4  # Frames prepared before they are due. Each holds one full-size picture.
    BACKLOG = 2  # Skip drawing when the window has not drawn this many.
    GUESS = False  # After a step to the next or last frame, prepare the one after it before it is asked for.
    THREADS = 0  # For decoding. 0 leaves it to FFmpeg, which takes one for each processor thread.

    shown = Signal(object)
    failed = Signal(str)
    stopped = Signal()  # Playback reached the end by itself.

    def __init__(self) -> None:
        super().__init__()
        self._wake = threading.Condition()
        self._request: tuple | None = None
        self._compositor: Compositor | None = None
        self._pending = 0  # Frames sent to the window that it has not drawn yet.
        self._quit = False
        self.skipped = 0  # Frames that came too late to be drawn, since the program started.
        self.sound: Sound | None = None  # Whoever wants to hear something sets this.
        self.lag = 0.0  # Seconds from sending a frame until it is drawn, on average. Then the screen shows it.
        self.screen = 0.0  # What the screen itself adds.
        self.late = 0.0  # Seconds that the sound output needs without telling, as set by the user.
        self._sent: deque[float] = deque(maxlen=8)
        self._index: FrameIndex | None = None
        self.start()

    def prepare(self, i: int, frame, compositor: Compositor | None, moving: bool):
        """What the window needs to draw frame ``i``. Called on several threads during playback."""
        raise NotImplementedError

    # -- called from the window
    def open(self, info: MediaInfo, index: FrameIndex) -> None:
        self._index = index
        self._hush()
        self._ask(("open", info, index))

    def unload(self) -> None:
        self._hush()
        self._ask(("unload",))

    def show_frame(self, i: int) -> None:
        self._hush()
        self._ask(("seek", i))

    def play(self, start: int, stop: int, speed: float = 1.0, loop: bool | tuple[int, int] = False) -> None:
        """``loop`` repeats ``start..stop``, or continues with another range once ``stop`` is reached."""
        again = (start, stop) if loop is True else loop or None
        clock = Clock()
        clock.lag = self.lag + self.screen - self.late
        if self.sound and self._index:
            time_of = self._index.time
            self.sound.play(Plan((time_of(start), time_of(stop)), again and (time_of(again[0]), time_of(again[1])),
                                 speed, clock))
        self._ask(("play", start, stop, speed, again, clock))

    def _hush(self) -> None:
        if self.sound:
            self.sound.stop()

    def set_compositor(self, compositor: Compositor | None) -> None:
        """Results to blend in. Takes effect with the next frame."""
        with self._wake:
            self._compositor = compositor

    def drawn(self) -> None:
        with self._wake:
            self._pending = max(0, self._pending - 1)
            if self._sent:
                took = min(0.1, time.perf_counter() - self._sent.popleft())
                self.lag += (took - self.lag) * 0.05

    def close(self) -> None:
        with self._wake:
            self._quit = True
            self._wake.notify_all()
        self.wait(5000)

    def _ask(self, request: tuple) -> None:
        with self._wake:
            # Opening must never be skipped by what is asked for next. That is done right after it.
            if self._request and self._request[0] == "open" and request[0] in ("seek", "play"):
                self._request = (*self._request[:3], request)
            else:
                self._request = request
            self._wake.notify_all()

    # -- thread
    def run(self) -> None:
        reader: FrameReader | None = None
        self._at, self._way, self._guess = -1, 0, None
        while True:
            if self._way and not self._asked():
                self._look_ahead(reader)
            with self._wake:
                while not self._request and not self._quit:
                    self._wake.wait()
                if self._quit:
                    break
                request, self._request = self._request, None
            try:
                if request[0] != "seek":
                    self._way, self._guess = 0, None
                if request[0] in ("open", "unload"):
                    if reader:
                        reader.close()
                        reader = None
                    if request[0] == "open":
                        reader = FrameReader(request[1], request[2], self.THREADS)
                        request = request[3] if len(request) > 3 else ("seek", 0)
                if reader and request[0] == "seek":
                    self._show(reader, request[1])
                elif reader and request[0] == "play":
                    self._play(reader, *request[1:])
            except CleanFrameError as exc:
                self.failed.emit(exc.full_text())
        if reader:
            reader.close()

    def _ready(self, i: int, frame, moving: bool):
        with self._wake:
            compositor = self._compositor
        return self.prepare(i, frame, compositor, moving)

    def _show(self, reader: FrameReader, i: int) -> None:
        way, self._at = i - self._at, i
        self._way = way if self.GUESS and abs(way) == 1 else 0
        guess, self._guess = self._guess, None
        with self._wake:
            fits = guess and guess[0] == i and guess[1] is self._compositor
        self._send(guess[2] if fits else self._ready(i, reader.frame(i), False))

    def _look_ahead(self, reader: FrameReader) -> None:
        i, self._way = self._at + self._way, 0
        if not 0 <= i < len(reader.index):
            return
        with self._wake:
            compositor = self._compositor
        try:
            self._guess = i, compositor, self.prepare(i, reader.frame(i), compositor, False)
        except CleanFrameError:
            self._guess = None  # It is reported when the frame is really asked for.

    def _send(self, shown) -> None:
        with self._wake:
            self._pending += 1
            self._sent.append(time.perf_counter())
        self.shown.emit(shown)

    def _asked(self) -> bool:
        return self._request is not None or self._quit

    def _wait(self, due: float) -> bool:
        """Until ``due``, or False as soon as something else is asked for.

        Windows ends a timed wait for a signal up to 16 ms late, which makes 24 fps alternate between 31 and 47 ms.
        Sleeping is exact, but cannot be interrupted. So the long part is a wait, and only the last part is slept."""
        with self._wake:
            if self._wake.wait_for(self._asked, max(0.0, due - time.perf_counter() - 0.018)):
                return False
        while (left := due - time.perf_counter()) > 0:
            time.sleep(min(left, 0.008))
            with self._wake:
                if self._asked():
                    return False
        return True

    def _play(self, reader: FrameReader, start: int, stop: int, speed: float, loop: tuple[int, int] | None,
              clock: Clock) -> None:
        """Frames are prepared a few ahead on two threads, since blending 4K takes longer than one frame lasts.

        Each frame has its place in stream time, and ``clock`` says when that is. See ``sound.py``."""
        index = reader.index
        heard = self.sound is not None and self.sound.state == "ok"  # Then the clock has to stay as it is.
        ahead: deque[tuple[float, int, Compositor | None, Future]] = deque()

        def show_next() -> bool:
            """False if something else was asked for meanwhile."""
            at, i, used, ready = ahead.popleft()
            shown = ready.result()
            if not self._wait(clock.due(at)):
                return False
            with self._wake:
                busy, now = self._pending > self.BACKLOG, self._compositor
            # Prepared with results that have been withdrawn since: not shown. The next ones are made without them.
            stale = used is not None and used is not now and (now is None or not now.covers(i, used))
            if busy or stale:
                self.skipped += 1
            else:
                self._send(shown)
            return True

        with ThreadPoolExecutor(2) as pool:
            soon, base = time.perf_counter() + self.AHEAD * 0.03, -index.time(start) / speed
            while True:
                first = True
                for i, frame in reader.frames(start, stop):
                    now, at = time.perf_counter(), base + index.time(i) / speed
                    if not clock.running:
                        clock.begin(max(soon, now + 0.01) - at)
                    late = now - clock.due(at)
                    if first and late > (0.3 if heard else -0.01):
                        clock.begin(now + 0.01 - at)  # Finding the beginning took longer than the last frame lasted.
                        late = -0.01
                    if first:
                        late = min(late, 0)  # With sound, it is shown late, and the next ones make up for it.
                    first = False
                    with self._wake:
                        if self._asked():
                            return
                    if late > 0:  # Falling behind: skip drawing rather than slow the video down.
                        self.skipped += 1
                        if late > 1.0:  # Decoding itself cannot keep up; carry on from here instead of skipping all.
                            clock.begin(now - at)
                        continue
                    with self._wake:
                        used = self._compositor
                    ahead.append((at, i, used, pool.submit(self.prepare, i, frame, used, True)))
                    if len(ahead) >= self.AHEAD and not show_next():
                        return
                if loop is None:
                    break
                while ahead:
                    if not show_next():
                        return
                # The next round begins when the last frame has had its time. Until then, its first frames are found.
                base += (index.time(stop) - index.time(loop[0])) / speed
                start, stop = loop
            while ahead:
                if not show_next():
                    return
        self._show(reader, stop - 1)
        self.stopped.emit()
