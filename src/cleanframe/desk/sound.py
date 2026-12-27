"""Playing the video's sound together with its pictures.

    window thread    asks: play this from there, stop, louder, other track
    picture thread   shows each frame when ``Clock`` says that it is due (desk/playback.py)
    decoder thread   decodes a second ahead
    speaker thread   keeps the output filled, compares it with the clock and corrects the clock

*Stream time* is the number of seconds since playing began, however often a loop has gone round. Each sample and each
frame has its place on it. The clock says when a stream time is due. Without sound it simply runs. With sound, the
output decides: it reports which sample is at the speakers, and the clock follows that, slowly enough that no picture
jumps.
When sound fails, the clock just goes on, so nothing that happens to it can stop the pictures.

docs/ui/AUDIO.md has the reasons and the measurements.
"""

from __future__ import annotations

import logging
import os
import statistics
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field

import numpy as np
from PySide6.QtCore import QThread, Signal

from ..media import FrameIndex, MediaInfo
from ..media.sound import SPEEDS, SoundReader, programme

log = logging.getLogger(__name__)


def device():
    """The way to the speakers on this system."""
    if os.environ.get("CLEANFRAME_SILENT"):  # Tests and tools, see tools/isolated.py.
        from . import silence

        return silence
    if sys.platform == "win32":
        from . import wasapi

        return wasapi
    from . import qtsink

    return qtsink


class Clock:
    """When something is due, as ``time.perf_counter``. One for each time that playing begins."""

    STEP = 0.0005  # The most that one correction moves the pictures.

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._origin = 0.0
        self.running = False  # Whether it is certain yet when the first picture comes.
        self.jumps = 0  # How often it was set anew.
        self.lag = 0.0  # Seconds from a frame being due to being on screen.

    def begin(self, origin: float) -> None:
        with self._lock:
            self._origin, self.running = origin, True
            self.jumps += 1

    def due(self, at: float) -> float:
        with self._lock:
            return self._origin + at

    def seen(self) -> float:
        """When stream time 0 is, or was, to be seen on screen. It should be heard at the same moment."""
        with self._lock:
            return self._origin + self.lag

    def follow(self, heard: float) -> float:
        """Stream time 0 was heard then. Move a little towards that. Returns how far apart they were."""
        with self._lock:
            apart = heard - self._origin - self.lag
            self._origin += min(self.STEP, max(-self.STEP, apart))
            return apart


@dataclass
class Plan:
    first: tuple[float, float]  # Seconds of the video.
    loop: tuple[float, float] | None
    speed: float
    clock: Clock = field(default_factory=Clock)

    def length(self) -> float:
        return float("inf") if self.loop else (self.first[1] - self.first[0]) / self.speed


class Decoder(threading.Thread):
    """Decodes a plan a little ahead. A newer request ends the older one at once."""

    AHEAD = 1.0

    def __init__(self) -> None:
        super().__init__(name="sound-decoder", daemon=True)
        self._wake = threading.Condition()
        self._task: tuple | None = None
        self._number = 0
        self._blocks: deque[np.ndarray] = deque()
        self._held, self._at, self._ended, self._quit, self._let_go = 0, 0, True, False, False
        self.error = ""
        self.start()

    def ask(self, info: MediaInfo, index: FrameIndex, track: int, rate: int, plan: Plan, skip: float) -> None:
        with self._wake:
            self._forget()
            self._task, self._ended, self.error = (info, index, track, rate, plan, skip), False, ""
            self._at = round(skip * rate)
            self._wake.notify_all()

    def drop(self) -> None:
        with self._wake:
            self._forget()
            self._wake.notify_all()

    def forget_file(self) -> None:
        """Close the video, so that it can be moved or replaced."""
        with self._wake:
            self._forget()
            self._let_go = True
            self._wake.notify_all()

    def _forget(self) -> None:
        self._number += 1
        self._task, self._ended, self._held = None, True, 0
        self._blocks.clear()

    def place(self) -> tuple[int, int, bool]:
        """Stream position of the next sample, how many are ready, and whether these are the last."""
        with self._wake:
            return self._at, self._held, self._ended

    def take(self, count: int) -> np.ndarray:
        """Up to ``count`` samples."""
        with self._wake:
            parts, n = [], 0
            while self._blocks and n < count:
                block = self._blocks.popleft()
                if len(block) > count - n:
                    self._blocks.appendleft(block[count - n :])
                    block = block[: count - n]
                parts.append(block)
                n += len(block)
            self._held -= n
            self._at += n
            if n:
                self._wake.notify_all()
        return np.concatenate(parts) if parts else np.zeros((0, 2), np.float32)

    def close(self) -> None:
        with self._wake:
            self._forget()
            self._quit = True
            self._wake.notify_all()
        self.join(5)

    def run(self) -> None:
        reader, what = None, None
        while True:
            with self._wake:
                self._wake.wait_for(lambda: self._task or self._quit or self._let_go)
                if self._quit:
                    break
                task, self._task, number = self._task, None, self._number
                close, self._let_go = self._let_go, False
            try:
                if close or what != (task[0].path, task[2], task[3]):
                    if reader:
                        reader.close()
                    reader = what = None
                if not task:
                    continue
                info, index, track, rate, plan, skip = task
                if reader is None:
                    reader, what = SoundReader(info, index, track, rate), (info.path, track, rate)
                for block in programme(reader, plan.first, plan.loop, plan.speed, skip):
                    with self._wake:
                        self._wake.wait_for(lambda n=number, r=rate: self._number != n or self._held < self.AHEAD * r)
                        if self._number != number:
                            break
                        self._blocks.append(block)
                        self._held += len(block)
            except Exception as exc:  # Whatever is wrong with a file, the next one has to work.
                log.warning("The sound cannot be decoded", exc_info=True)
                with self._wake:
                    if self._number == number:
                        self.error = str(exc)
                reader = what = None
            with self._wake:
                if self._number == number:
                    self._ended = True
        if reader:
            reader.close()


class Sound(QThread):
    """The speaker thread, and what the window uses.

    ``state``: ``none`` (the video has no sound), ``ok``, ``speed`` (too fast or slow for sound), ``device`` (nothing to
    play it with) or ``damaged``. Muting is no state: the sound then runs unheard, and still is the clock."""

    changed = Signal()

    ROOM = 0.2  # Seconds the output holds. Enough for any pause this program makes; stopping empties it at once.
    APART = 0.04  # Sound and picture further apart than this are put together again, instead of slowly.
    RETRY = 1.0  # Seconds between two looks for a better or a new output.
    IDLE = 4.0  # Seconds until an unused output is given back.

    def __init__(self, output=None) -> None:
        super().__init__()
        self._output = output or device()
        self._wake = threading.Condition()
        self._quit = False
        self._source: tuple[MediaInfo, FrameIndex, int] | None = None
        self._plan: Plan | None = None
        self._asked = 0  # Counts requests, so that the thread knows when what it does is out of date.
        self._level, self._key = 1.0, ""
        self.state, self.detail, self.used = "none", "", ""  # ``used``: key of the output in use.
        self.apart: deque[float] = deque(maxlen=3000)  # For measuring: sound minus picture, in seconds.
        self.restarts = 0
        self.decoder = Decoder()
        self.start()

    # -- called from the window
    def open(self, info: MediaInfo, index: FrameIndex, track: int | None) -> None:
        """``track``: the number of the stream in the file."""
        with self._wake:
            self._source = None if track is None else (info, index, track)
            self._asked += 1
            self._wake.notify_all()
        self._tell("none" if track is None else "ok")

    def unload(self) -> None:
        with self._wake:
            self._source = self._plan = None
            self._asked += 1
            self._wake.notify_all()
        self.decoder.forget_file()
        self._tell("none")

    def play(self, plan: Plan) -> None:
        with self._wake:
            self._plan = plan
            self._asked += 1
            self._wake.notify_all()

    def stop(self) -> None:
        with self._wake:
            if self._plan is None:
                return
            self._plan = None
            self._asked += 1
            self._wake.notify_all()

    def choose_track(self, track: int) -> None:
        """Also while playing."""
        with self._wake:
            if self._source:
                self._source = (*self._source[:2], track)
                self._asked += 1
                self._wake.notify_all()

    def choose_output(self, key: str) -> None:
        with self._wake:
            if key != self._key:
                self._key = key
                self._asked += 1
                self._wake.notify_all()

    def set_level(self, level: float) -> None:
        """0 to 1, as the ear hears it."""
        with self._wake:
            self._level = min(1.0, max(0.0, level)) ** 2
            self._wake.notify_all()

    def outputs(self) -> list[tuple[str, str]]:
        try:
            return self._output.outputs()
        except Exception:  # Whatever a driver does, it is only a list.
            log.warning("Sound outputs cannot be listed", exc_info=True)
            return []

    def close(self) -> None:
        with self._wake:
            self._quit = True
            self._wake.notify_all()
        self.wait(5000)
        self.decoder.close()

    # -- thread
    def _tell(self, state: str, detail: str = "") -> None:
        if (state, detail) != (self.state, self.detail):
            self.state, self.detail = state, detail
            self.changed.emit()

    def run(self) -> None:
        sink, level, handled, heard = None, None, -1, deque(maxlen=15)
        plan = source = None
        key, looked, rested, jumps = "", 0.0, 0.0, 0
        joined = False  # Whether samples of the plan are being written, rather than silence.
        first = 0  # Written samples minus stream position, once joined.
        while True:
            with self._wake:
                self._wake.wait_for(lambda h=handled, v=level, on=sink is not None: self._quit or self._asked != h or (
                    on and self._level != v), 0.01 if plan else 0.5 if sink else None)
                if self._quit:
                    break
                if self._asked != handled:
                    handled, plan, source, wanted = self._asked, self._plan, self._source, self._key
                    fresh = True
                else:
                    fresh = False
                volume = self._level
            now = time.perf_counter()
            try:
                if fresh:
                    if sink:
                        sink.empty()
                    if wanted != key:
                        key, sink = wanted, self._shut(sink)
                    heard.clear()
                    joined, rested, looked = False, now, 0.0
                    if not plan or not source:
                        plan = None
                        self.decoder.drop()
                        continue
                    if not SPEEDS[0] <= plan.speed <= SPEEDS[1]:
                        self._tell("speed")
                        plan = None
                        self.decoder.drop()
                        continue
                    jumps = 0
                    if sink:  # Already while the output starts. If that is not known yet, a moment later.
                        self.decoder.ask(*source, sink.rate, plan, self._now(plan))
                if not plan:
                    if sink and now - rested > self.IDLE:
                        sink = self._shut(sink)
                    elif sink and volume != level:
                        sink.volume(volume)
                        level = volume
                    continue
                if now - looked > self.RETRY:
                    looked, before = now, sink
                    sink = self._look(sink, key)
                    if sink is not before:
                        level = None
                        heard.clear()
                        joined = False
                        self.decoder.ask(*source, sink.rate, plan, self._now(plan))
                if sink is None:
                    continue
                if self.decoder.error:
                    self._tell("damaged", self.decoder.error)
                    sink.empty()
                    plan = None
                    continue
                if volume != level:
                    sink.volume(volume)
                    level = volume
                if not sink.running:  # Silence first, because where a sample is can only be seen once some are heard.
                    sink.write(np.zeros((min(sink.free(), sink.rate // 25), 2), np.float32))
                    sink.start()
                    self._tell("ok")
                    continue
                if found := sink.heard():
                    heard.append(found[1] - found[0] / sink.rate)
                clock = plan.clock
                if clock.running and len(heard) >= 2:
                    zero = statistics.median(heard)  # When the first written sample was, or will be, heard.
                    if joined:
                        if jumps != clock.jumps or abs(zero + first / sink.rate - clock.seen()) > self.APART:
                            self.restarts += 1
                            sink.empty()
                            heard.clear()
                            joined = False
                            self.decoder.ask(*source, sink.rate, plan, self._now(plan))
                            continue
                        self.apart.append(clock.follow(zero + first / sink.rate))
                    else:
                        joined, first = self._join(sink, plan, source, zero)
                        jumps = clock.jumps
                self._fill(sink, joined)
                if joined and (rest := self.decoder.place())[2] and not rest[1] and \
                        found and found[0] >= sink.written - 1:
                    plan, rested = None, now  # Everything was heard.
                    sink.empty()
            except Exception as exc:  # Drivers fail in many ways. The pictures go on, and it is tried again.
                log.info("Sound output: %s", exc)
                self._tell("device", str(exc))
                sink, looked = self._shut(sink), now
                heard.clear()
                joined, level = False, None
        self._shut(sink)

    @staticmethod
    def _now(plan: Plan) -> float:
        """The stream time that a sample decoded from now on could still be heard at."""
        if not plan.clock.running:
            return 0.0
        return max(0.0, time.perf_counter() - plan.clock.seen() + 0.1)

    def _look(self, sink, key: str):
        """Keep the output, or take the one that should be used by now."""
        if sink is not None:
            best = key if key and any(k == key for k, _ in self._output.outputs()) else self._output.default()
            if best == sink.key or not best:
                return sink
            log.info("Changing the sound output")
            self._shut(sink)
        try:
            new = self._output.Sink(key, 0, self.ROOM)
        except Exception as exc:
            if not key or not getattr(exc, "gone", False):
                raise
            new = self._output.Sink("", 0, self.ROOM)  # The chosen one is not there. It is taken again when it is.
        self.used = new.key
        log.info("Sound plays at %s samples a second through %s", new.rate, self._output.__name__.rpartition(".")[2])
        self._tell("ok")
        return new

    @staticmethod
    def _shut(sink) -> None:
        if sink is not None:
            try:
                sink.close()
            except Exception:
                log.info("The sound output did not close", exc_info=True)

    def _join(self, sink, plan: Plan, source, zero: float) -> tuple[bool, int]:
        """Bring the decoder to what is due when the next written sample is heard. False if it needs another moment."""
        rate = sink.rate
        # The stream position that belongs to the next sample that is written.
        due = round((zero + sink.written / rate - plan.clock.seen()) * rate)
        at, ready, ended = self.decoder.place()
        if at - due > 0.6 * rate or due - at > 0.6 * rate + ready:
            if not (ended and due > at):
                self.decoder.ask(*source, rate, plan, max(0.0, due / rate + 0.05))
            return False, 0
        if due < at:
            n = min(sink.free(), at - due)
            sink.write(np.zeros((n, 2), np.float32))
            if n < at - due:
                return False, 0
        elif len(self.decoder.take(due - at)) < due - at:
            return False, 0
        return True, sink.written - self.decoder.place()[0]

    def _fill(self, sink, joined: bool) -> None:
        room = sink.free()
        if not joined:  # Little, as the sound has to wait for it. But never nothing, or the output stops.
            waiting = sink.written and round(sink.rate * 0.06) - (round(sink.rate * self.ROOM) - room)
            if waiting > 0:
                sink.write(np.zeros((min(room, waiting), 2), np.float32))
            return
        if room:
            sink.write(self.decoder.take(room))


__all__ = ["Clock", "Decoder", "Plan", "Sound", "device"]
