"""An output that nobody hears and that keeps exact time. For tests and tools, which must not make a sound."""

from __future__ import annotations

import time

KEY = "silence"


class SoundError(Exception):
    gone = False


def default() -> str:
    return KEY


def outputs() -> list[tuple[str, str]]:
    return [(KEY, "Speakers")]


class Sink:
    WAIT = 0.03  # Until the first sample is heard. Real ones need this long, too.

    def __init__(self, key: str = "", rate: int = 0, seconds: float = 0.2) -> None:
        self.key, self.rate = KEY, rate or 48000
        self.room, self.written, self.running, self._began = round(seconds * self.rate), 0, False, 0.0

    def _played(self) -> int:
        return max(0, min(self.written, int((time.perf_counter() - self._began) * self.rate))) if self.running else 0

    def free(self) -> int:
        return self.room - self.written + self._played()

    def write(self, samples) -> None:
        if self.running and len(samples) and self._played() >= self.written:
            self._began = time.perf_counter() - self.written / self.rate  # It ran dry and waited.
        self.written += len(samples)

    def start(self) -> None:
        self.running, self._began = True, time.perf_counter() + self.WAIT

    def heard(self) -> tuple[float, float] | None:
        n = self._played()
        return (n, self._began + n / self.rate) if n else None

    def volume(self, level: float) -> None:
        pass

    def empty(self) -> None:
        self.running, self.written = False, 0

    close = empty
