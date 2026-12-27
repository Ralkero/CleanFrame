"""Playing samples through Windows' own audio interface (WASAPI, shared mode), called directly.

Why not Qt's ``QAudioSink``: it only says how many samples it took over, which is 80 to 95 ms ahead of what is heard and
differs with every start. ``IAudioClock`` knows which sample is at the speakers and when, and pictures have to follow
that. Measured in docs/ui/AUDIO.md. Elsewhere than on Windows ``qtsink.py`` is used.

Everything here belongs to the one thread that made it.
"""

from __future__ import annotations

import ctypes
import time
import uuid
from ctypes import byref, c_float, c_int, c_longlong, c_uint32, c_uint64, c_ulong, c_void_p
from ctypes import wintypes as w

import numpy as np

#: Windows converts to what the device wants, with its better resampler.
CONVERT = 0x80000000 | 0x08000000
GONE = {0x88890004, 0x88890026, 0x88890010, 0x80070490}  # Unplugged, another session took over, no service, not found.


class SoundError(Exception):
    """The text is technical. ``gone``: the device is not there (any more), rather than broken."""

    def __init__(self, text: str, code: int = 0) -> None:
        super().__init__(f"{text} ({code:08x})" if code else text)
        self.gone = code in GONE


class _Guid(ctypes.Structure):
    _fields_ = [("bytes", ctypes.c_ubyte * 16)]

    def __init__(self, text: str) -> None:
        super().__init__()
        ctypes.memmove(byref(self), uuid.UUID(text).bytes_le, 16)


class _Format(ctypes.Structure):  # WAVEFORMATEX
    _pack_ = 1
    _fields_ = [("tag", w.WORD), ("channels", w.WORD), ("rate", w.DWORD), ("bytes", w.DWORD), ("align", w.WORD),
                ("bits", w.WORD), ("extra", w.WORD)]


class _Key(ctypes.Structure):
    _fields_ = [("guid", _Guid), ("number", w.DWORD)]


class _Variant(ctypes.Structure):
    _fields_ = [("kind", w.WORD), ("pad", w.WORD * 3), ("text", c_void_p), ("more", c_void_p)]


ENUMERATOR = "BCDE0395-E52F-467C-8E3D-C4579291692E", "A95664D2-9614-4F35-A746-DE8DB63617E6"
CLIENT = "1CB9AD4C-DBFA-4C32-B178-C2F568A703B2"
RENDER = "F294ACFC-3146-4483-A7BF-ADDCA7C260E2"
CLOCK = "CD63314F-3FBA-4A1B-812C-EF96358728E7"
VOLUME = "93014887-242D-4068-8A15-CF5E93B90FE3"
NAME = "A45C254E-DF1C-4EFD-8020-67D146A850E0", 14


class _Com:
    """One COM object. Methods are called by their number."""

    def __init__(self) -> None:
        self.at = c_void_p()

    def __call__(self, what: str, number: int, *args) -> int:
        table = ctypes.cast(self.at, ctypes.POINTER(ctypes.POINTER(c_void_p)))[0]
        kinds = [type(a) if isinstance(a, ctypes._SimpleCData) else c_void_p for a in args]
        code = ctypes.WINFUNCTYPE(ctypes.c_long, c_void_p, *kinds)(table[number])(self.at, *args)
        if code < 0:
            raise SoundError(what, code & 0xFFFFFFFF)
        return code

    def release(self) -> None:
        if self.at:
            at, self.at = self.at, c_void_p()
            table = ctypes.cast(at, ctypes.POINTER(ctypes.POINTER(c_void_p)))[0]
            ctypes.WINFUNCTYPE(c_ulong, c_void_p)(table[2])(at)


def _ole():
    ole = ctypes.WinDLL("ole32")
    ole.CoTaskMemFree.argtypes = [c_void_p]
    return ole


def _text(pointer: c_void_p) -> str:
    text = ctypes.wstring_at(pointer) if pointer else ""
    _ole().CoTaskMemFree(pointer)
    return text


class _Enumerator(_Com):
    def __init__(self) -> None:
        super().__init__()
        ole = _ole()
        ole.CoInitializeEx(None, 0)  # Harmless if this thread did it before.
        code = ole.CoCreateInstance(byref(_Guid(ENUMERATOR[0])), None, 23, byref(_Guid(ENUMERATOR[1])), byref(self.at))
        if code:
            raise SoundError("Windows' sound service cannot be reached", code & 0xFFFFFFFF)

    def device(self, key: str) -> _Com:
        device = _Com()
        if key:
            self("The chosen output is not there", 5, ctypes.c_wchar_p(key), byref(device.at))
        else:
            self("There is no sound output", 4, c_int(0), c_int(0), byref(device.at))
        return device


def _key(device: _Com) -> str:
    text = c_void_p()
    device("The output has no name", 5, byref(text))
    return _text(text)


def default() -> str:
    """The key of the output that Windows uses now, empty if there is none."""
    try:
        found = _Enumerator()
    except SoundError:
        return ""
    try:
        device = found.device("")
        try:
            return _key(device)
        finally:
            device.release()
    except SoundError:
        return ""
    finally:
        found.release()


def outputs() -> list[tuple[str, str]]:
    """Every output that can be used now, as key and name."""
    out, found = [], _Enumerator()
    listed, count = _Com(), c_uint32()
    try:
        found("Outputs cannot be listed", 3, c_int(0), c_ulong(1), byref(listed.at))
        listed("Outputs cannot be counted", 3, byref(count))
        for n in range(count.value):
            device, store, value = _Com(), _Com(), _Variant()
            try:
                listed("An output is not there", 4, c_uint32(n), byref(device.at))
                device("An output says nothing about itself", 4, c_ulong(0), byref(store.at))
                store("An output has no name", 5, byref(_Key(_Guid(NAME[0]), NAME[1])), byref(value))
                name = ctypes.wstring_at(value.text) if value.kind == 31 and value.text else f"Output {n + 1}"
                _ole().PropVariantClear(byref(value))
                out.append((_key(device), name))
            except SoundError:
                continue  # It went away meanwhile.
            finally:
                store.release()
                device.release()
    finally:
        listed.release()
        found.release()
    return out


class Sink:
    """An open output for stereo samples of 32-bit floats. ``key`` is empty for the one that Windows uses."""

    CHANNELS = 2

    def __init__(self, key: str = "", rate: int = 0, seconds: float = 0.2) -> None:
        self.parts = [_Com() for _ in range(4)]
        self.client, self.render, self.clock, self.loudness = self.parts
        self.written, self.running = 0, False
        found = _Enumerator()
        device = _Com()
        try:
            device = found.device(key)
            self.key = _key(device)
            device("The output cannot be opened", 3, byref(_Guid(CLIENT)), c_ulong(23), None, byref(self.client.at))
            if not rate:
                mix = c_void_p()
                self.client("The output does not say what it wants", 8, byref(mix))
                rate = _Format.from_address(mix.value).rate
                _ole().CoTaskMemFree(mix)
            self.rate = rate
            form = _Format(3, 2, rate, rate * 8, 8, 32, 0)
            self.client("The output does not take this kind of sound", 3, c_int(0), c_ulong(CONVERT),
                        c_longlong(int(seconds * 1e7)), c_longlong(0), byref(form), None)
            room = c_uint32()
            self.client("The output has no buffer", 4, byref(room))
            self.room = room.value  # Samples that fit.
            for part, name in ((self.render, RENDER), (self.clock, CLOCK), (self.loudness, VOLUME)):
                self.client("The output is incomplete", 14, byref(_Guid(name)), byref(part.at))
            ticks = c_uint64()
            self.clock("The output has no clock", 3, byref(ticks))
            self.ticks = ticks.value
        except BaseException:
            self.close()
            raise
        finally:
            device.release()
            found.release()

    def free(self) -> int:
        """How many samples can be written now."""
        waiting = c_uint32()
        self.client("The output is gone", 6, byref(waiting))
        return self.room - waiting.value

    def write(self, samples: np.ndarray) -> None:
        """At most ``free()`` of them, as rows of left and right."""
        n = len(samples)
        if n:
            to = c_void_p()
            self.render("The output takes nothing", 3, c_uint32(n), byref(to))
            # Copied into Windows' memory by numpy. An address of a temporary array would outlive the array: what the
            # decoder hands out is often stored the other way round, and so needs one.
            np.frombuffer((c_float * (n * 2)).from_address(to.value), np.float32).reshape(n, 2)[:] = samples
            self.render("The output takes nothing", 4, c_uint32(n), c_ulong(0))
            self.written += n

    def start(self) -> None:
        if not self.running:
            self.client("The output does not start", 10)
            self.running = True

    def heard(self) -> tuple[float, float] | None:
        """How many samples have reached the speakers, and when (``time.perf_counter``) that was the case. None until
        the first one has."""
        place, when = c_uint64(), c_uint64()
        self.clock("The output is gone", 4, byref(place), byref(when))
        return (place.value * self.rate / self.ticks, when.value / 1e7) if place.value else None

    def volume(self, level: float) -> None:
        """Only for this stream, at once, and not in Windows' volume mixer, which would remember it."""
        count = c_uint32()
        self.loudness("The output has no volume", 3, byref(count))
        self.loudness("The output has no volume", 6, count, byref((c_float * count.value)(*[level] * count.value)))

    def empty(self) -> None:
        """Stop at once and forget everything that was not heard yet."""
        if self.running:
            self.client("The output does not stop", 11)
            self.running = False
        self.client("The output cannot be emptied", 12)
        self.written = 0

    def close(self) -> None:
        if self.running:
            try:
                self.client("", 11)
            except SoundError:
                pass  # It is gone already.
            self.running = False
        for part in reversed(self.parts):
            part.release()


assert abs(time.get_clock_info("perf_counter").resolution - 1e-7) < 1e-9  # The same counter that Windows' audio uses.
