"""Playing samples through Qt, for systems other than Windows. The same interface as ``wasapi.py``.

Qt says how many samples it took over, not which one is heard. ``BEHIND`` stands for the difference. It was measured on
Windows; on Linux it is a guess, and the setting for the sound's delay is there to correct it."""

from __future__ import annotations

import sys
import time

import numpy as np
from PySide6.QtCore import QAbstractEventDispatcher, QEventLoop
from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices

BEHIND = 0.086 if sys.platform == "win32" else 0.03


class SoundError(Exception):
    gone = False


class NoOutput(SoundError):
    gone = True


def default() -> str:
    found = QMediaDevices.defaultAudioOutput()
    return "" if found.isNull() else bytes(found.id()).decode("utf-8", "replace")


def outputs() -> list[tuple[str, str]]:
    return [(bytes(d.id()).decode("utf-8", "replace"), d.description()) for d in QMediaDevices.audioOutputs()]


class Sink:
    def __init__(self, key: str = "", rate: int = 0, seconds: float = 0.2) -> None:
        found = QMediaDevices.defaultAudioOutput() if not key else next(
            (d for d in QMediaDevices.audioOutputs() if bytes(d.id()).decode("utf-8", "replace") == key), None)
        if found is None or found.isNull():
            raise NoOutput("There is no such sound output")
        self.key = bytes(found.id()).decode("utf-8", "replace")
        self.rate = rate or found.preferredFormat().sampleRate() or 48000
        form = QAudioFormat()
        form.setSampleRate(self.rate)
        form.setChannelCount(2)
        form.setSampleFormat(QAudioFormat.SampleFormat.Float)
        self.whole = not found.isFormatSupported(form)
        if self.whole:
            form.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        if not found.isFormatSupported(form):
            raise SoundError("The output does not take stereo sound")
        self.size = 4 if self.whole else 8
        self.sink = QAudioSink(found, form)
        self.sink.setBufferSize(round(seconds * self.rate) * self.size)
        self.written, self.running, self.io, self._early = 0, False, None, []

    def _check(self) -> None:
        if (loop := QAbstractEventDispatcher.instance()) is not None:
            loop.processEvents(QEventLoop.ProcessEventsFlag.AllEvents)
        if self.running and self.sink.error().name not in ("NoError", "UnderrunError"):  # Its type depends on Qt.
            raise NoOutput(f"The output stopped: {self.sink.error()}")

    def free(self) -> int:
        self._check()
        return self.sink.bytesFree() // self.size if self.running else round(0.2 * self.rate) - self.written

    def write(self, samples: np.ndarray) -> None:
        data = (np.clip(samples, -1, 1) * 32767).astype("<i2") if self.whole else np.asarray(samples, "<f4")
        if self.running:
            self.io.write(data.tobytes())
        else:
            self._early.append(data.tobytes())
        self.written += len(samples)

    def start(self) -> None:
        if not self.running:
            self.io = self.sink.start()
            if self.io is None:
                raise SoundError("The output does not start")
            self.running = True
            self.io.write(b"".join(self._early))
            self._early = []

    def heard(self) -> tuple[float, float] | None:
        self._check()
        done = self.sink.processedUSecs() / 1e6
        return (done * self.rate, time.perf_counter() + BEHIND) if done > 0 else None

    def volume(self, level: float) -> None:
        self.sink.setVolume(level)

    def empty(self) -> None:
        self.sink.reset()
        self.running, self.written, self._early = False, 0, []

    def close(self) -> None:
        self.sink.reset()
        self.running = False


__all__ = ["Sink", "SoundError", "default", "outputs"]
