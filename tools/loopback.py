"""Hears what Windows sends to the speakers, with the exact time of every sample. For measuring sound against pictures.

This is WASAPI's loopback of the default output, after Windows' mixer and before the sound hardware. The times are those
of ``time.perf_counter``. Everything stays in memory and only positions of the test clicks are looked for, because other
programs could be playing something at the same moment.
"""

from __future__ import annotations

import ctypes
import threading
import time
import uuid
from ctypes import wintypes as w

import numpy as np

ole = ctypes.OleDLL("ole32")


class GUID(ctypes.Structure):
    _fields_ = [("d1", w.DWORD), ("d2", w.WORD), ("d3", w.WORD), ("d4", ctypes.c_ubyte * 8)]

    def __init__(self, text: str) -> None:
        super().__init__()
        ctypes.memmove(ctypes.byref(self), uuid.UUID(text).bytes_le, 16)


class Format(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("tag", w.WORD), ("channels", w.WORD), ("rate", w.DWORD), ("bytes", w.DWORD), ("align", w.WORD),
                ("bits", w.WORD), ("extra", w.WORD)]


def call(thing, number: int, *args):
    """Method ``number`` of a COM object."""
    table = ctypes.cast(thing, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    kinds = [type(a) if isinstance(a, ctypes._SimpleCData) else ctypes.c_void_p for a in args]
    code = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *kinds)(table[number])(thing, *args)
    if code < 0:
        raise OSError(f"COM method {number}: {code & 0xFFFFFFFF:08x}")
    return code


class Loopback(threading.Thread):
    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.blocks: list[tuple[float, np.ndarray]] = []  # When the first sample was due, and the left channel.
        self.rate, self.error, self._end, self._ready = 0, None, threading.Event(), threading.Event()

    def __enter__(self) -> Loopback:
        self.start()
        self._ready.wait(5)
        if self.error:
            raise self.error
        return self

    def __exit__(self, *_exc) -> None:
        self._end.set()
        self.join(5)

    def run(self) -> None:
        try:
            self._run()
        except OSError as exc:
            self.error = exc
        self._ready.set()

    def _run(self) -> None:
        ole.CoInitializeEx(None, 0)
        maker, device, client, capture = (ctypes.c_void_p() for _ in range(4))
        ole.CoCreateInstance(ctypes.byref(GUID("BCDE0395-E52F-467C-8E3D-C4579291692E")), None, 23,
                             ctypes.byref(GUID("A95664D2-9614-4F35-A746-DE8DB63617E6")), ctypes.byref(maker))
        call(maker, 4, ctypes.c_int(0), ctypes.c_int(0), ctypes.byref(device))
        call(device, 3, ctypes.byref(GUID("1CB9AD4C-DBFA-4C32-B178-C2F568A703B2")), ctypes.c_ulong(23), None,
             ctypes.byref(client))
        form = ctypes.POINTER(Format)()
        call(client, 8, ctypes.byref(form))
        f = form.contents
        if f.bits != 32:
            raise OSError("The mixer does not use 32-bit samples")
        self.rate = f.rate
        call(client, 3, ctypes.c_int(0), ctypes.c_ulong(0x20000), ctypes.c_longlong(2_000_000), ctypes.c_longlong(0),
             form, None)
        call(client, 14, ctypes.byref(GUID("C8ADBD64-E71E-48A0-A4DE-185C395CD317")), ctypes.byref(capture))
        call(client, 10)
        self._ready.set()
        while not self._end.is_set():
            time.sleep(0.005)
            while True:
                data, frames, flags = ctypes.c_void_p(), ctypes.c_uint32(), ctypes.c_ulong()
                place, when = ctypes.c_uint64(), ctypes.c_uint64()
                call(capture, 3, *(ctypes.byref(x) for x in (data, frames, flags, place, when)))
                if frames.value:
                    count = frames.value * f.channels
                    values = np.frombuffer((ctypes.c_float * count).from_address(data.value), np.float32)
                    left = values.reshape(-1, f.channels)[:, 0].copy()
                    self.blocks.append((when.value / 1e7, left * (not flags.value & 2)))
                call(capture, 4, ctypes.c_uint32(frames.value))
                if not frames.value:
                    break
        call(client, 11)

    def beeps(self, tone: float, length: float, level: float) -> list[float]:
        """The middles of short bursts of one tone (``clips.beeps``), also among other sounds."""
        found = []
        for when, x in self._runs():
            n = round(length * self.rate)
            if len(x) < 2 * n:
                continue
            window = np.sin(np.pi * np.arange(n) / n) ** 2
            size = len(x) + n
            spectrum = np.fft.fft(x * np.exp(-2j * np.pi * tone * np.arange(len(x)) / self.rate), size)
            strength = np.abs(np.fft.ifft(spectrum * np.fft.fft(window, size)))[n // 2 :][: len(x)]
            strength *= 2 / (window**2).sum()  # One for a burst of full volume.
            over = np.flatnonzero(strength >= level)
            for group in np.split(over, np.flatnonzero(np.diff(over) > n) + 1):
                if len(group):
                    found.append(when + int(group[np.argmax(strength[group])]) / self.rate)
        return found

    def _runs(self):
        """What was recorded without a pause, as (time of the first sample, samples)."""
        run, start, end = [], 0.0, -1.0
        for when, block in list(self.blocks):
            if run and abs(when - end) > 0.002:
                yield start, np.concatenate(run)
                run = []
            if not run:
                start = when
            run.append(np.asarray(block, np.float64))
            end = when + len(block) / self.rate
        if run:
            yield start, np.concatenate(run)

    def clicks(self, level: float, apart: float = 0.05) -> list[float]:
        """Times at which something as loud as ``level`` begins after silence."""
        found, last = [], -1.0
        for when, block in list(self.blocks):
            for n in np.flatnonzero(np.abs(block) >= level):
                t = when + n / self.rate
                if t - last > apart:
                    found.append(t)
                last = t
        return found
