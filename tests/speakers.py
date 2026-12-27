"""A pretended sound output that keeps what was played and knows when each sample was heard. It can be slow, wrong by
a few parts in a million like real ones, and fail like them. It says nothing about real hardware, which is what
tools/check_sync.py is for."""

from __future__ import annotations

import time

import numpy as np


class Gone(Exception):
    gone = True


class Speakers:
    """Stands in for the module ``wasapi``."""

    __name__ = "tests.speakers"

    def __init__(self, rate: int = 48000, wait: float = 0.04, skew: float = 0.0) -> None:
        self.rate, self.wait, self.skew = rate, wait, skew
        self.present, self.usual = {"a": "Speakers", "b": "Headphones"}, "a"
        self.heard: list[tuple[float, np.ndarray]] = []  # When a piece began to be heard, and its samples.
        self.opened: list[str] = []
        self.level = 1.0
        self.refuse = False

    def default(self) -> str:
        return self.usual if self.usual in self.present else ""

    def outputs(self):
        return list(self.present.items())

    def Sink(self, key="", rate=0, seconds=0.2):  # noqa: N802
        key = key or self.default()
        if self.refuse or key not in self.present:
            raise Gone("not there")
        self.opened.append(key)
        return _Sink(self, key, seconds)

    def clicks(self, level: float = 0.16, apart: float = 0.03) -> list[float]:
        out, last = [], -1.0
        for when, block in self.heard:
            for n in np.flatnonzero(np.abs(block).max(1, initial=0) >= level):
                t = when + n / self.rate
                if t - last > apart:
                    out.append(t)
                last = t
        return out


class _Sink:
    def __init__(self, home: Speakers, key: str, seconds: float) -> None:
        self.home, self.key, self.rate = home, key, home.rate
        self.room = round(seconds * self.rate)
        self.real = self.rate * (1 + home.skew)  # Samples it really plays in a second.
        self.written, self.running, self.began, self.queue = 0, False, 0.0, []

    def _check(self) -> None:
        if self.key not in self.home.present or self.home.refuse:
            raise Gone("unplugged")

    def _played(self, now=None) -> int:
        if not self.running:
            return 0
        return max(0, min(self.written, int(((now or time.perf_counter()) - self.began) * self.real)))

    def free(self) -> int:
        self._check()
        return self.room - (self.written - self._played())

    def write(self, samples) -> None:
        self._check()
        assert len(samples) <= self.free() + 1, "more than fits"
        if self.running and len(samples) and self._played() >= self.written:  # It ran dry and waited.
            self.began = time.perf_counter() - self.written / self.real
        self.queue.append((self.written, np.array(samples, np.float32)))
        self.written += len(samples)

    def start(self) -> None:
        self._check()
        self.running, self.began = True, time.perf_counter() + self.home.wait

    def heard(self):
        self._check()
        now = time.perf_counter()
        n = self._played(now)
        return (n, self.began + n / self.real) if n else None

    def volume(self, level: float) -> None:
        self.home.level = level

    def _keep(self) -> None:
        n = self._played()
        for at, block in self.queue:
            if at < n:
                self.home.heard.append((self.began + at / self.real, block[: n - at]))

    def empty(self) -> None:
        self._keep()
        self.written, self.running, self.queue = 0, False, []

    def close(self) -> None:
        self.empty()
