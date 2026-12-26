"""Small films whose sound tells when it is: a flash and a click together at known times. Made by the tests."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import av
import numpy as np

CLICK = 0.4
BEEP, TONE = 0.006, 14000


def beeps(times, seconds: float, rate: int, channels: int = 2) -> np.ndarray:
    """Like ``clicks``, but 6 ms of one high tone each, which can be found again among other sounds. Quieter."""
    out = np.zeros(round(seconds * rate), np.float32)
    burst = np.arange(round(BEEP * rate)) / rate
    burst = CLICK * np.sin(2 * np.pi * TONE * burst) * np.sin(np.pi * burst / BEEP) ** 2
    for t in times:
        n = round((t - BEEP / 2) * rate)
        out[n : n + len(burst)] = burst[: max(0, len(out) - n)]
    return np.repeat(out[None], channels, 0)


def clicks(times, seconds: float, rate: int, channels: int = 2, hum: float = 0.0) -> np.ndarray:
    """A 2 ms burst at each time, as channels by samples."""
    out = np.zeros(round(seconds * rate), np.float32)
    if hum:
        out += hum * np.sin(np.arange(len(out)) * 2 * np.pi * 220 / rate)
    for t in times:
        n = round(t * rate)
        m = min(len(out) - n, round(0.002 * rate))
        if n >= 0 and m > 0:
            out[n : n + m] = CLICK * np.sign(np.sin(2 * np.pi * 3000 * (np.arange(m) + 0.5) / rate))
    return np.repeat(out[None], channels, 0)


LAYOUTS = {1: "mono", 2: "stereo", 6: "5.1", 8: "7.1"}


def film(path: Path, *, fps=25, frames: int = 100, tracks=(), size=(64, 48), times=None, start: float = 0.0,
         codec: str = "libx264", flashes=(), gop: int = 12, subtitles=(), chapters=(), vcodec_options=None) -> Path:
    """``tracks``: dictionaries with ``samples`` (channels by samples), ``rate``, ``codec``, and optionally ``delay``
    in seconds, ``language``, ``title`` and ``holes`` as ranges of seconds that are left out. ``times``: when each
    picture is shown, for an uneven film."""
    fps = Fraction(fps).limit_denominator(1001)
    base = Fraction(1, 90000)
    when = [Fraction(n) / fps for n in range(frames)] if times is None else [Fraction(t).limit_denominator(90000)
                                                                             for t in times]
    lit = {min(range(len(when)), key=lambda k: abs(float(when[k]) - t)) for t in flashes}
    with av.open(str(path), "w") as out:
        v = out.add_stream(codec, rate=fps, options={"g": str(gop), "crf": "20", "preset": "ultrafast",
                                                     **(vcodec_options or {})})
        v.width, v.height, v.pix_fmt = *size, "yuv420p"
        v.time_base = v.codec_context.time_base = base
        sound = []
        for t in tracks:
            a = out.add_stream(t["codec"], rate=t["rate"], layout=LAYOUTS[len(t["samples"])])
            if "options" in t:
                a.codec_context.options = t["options"]
            for key in ("language", "title"):
                if key in t:
                    a.metadata[key] = t[key]
            sound.append((t, a))
        packets = []
        for i in range(len(when)):
            picture = np.full((size[1], size[0], 3), 235 if i in lit else 20 + i * 7 % 60, np.uint8)
            picture[: size[1] // 4, : size[0] // 2] = (i * 37 % 256, i * 11 % 256, i % 256)
            frame = av.VideoFrame.from_ndarray(picture, "rgb24").reformat(format="yuv420p")
            frame.pts, frame.time_base = round((when[i] + Fraction(start).limit_denominator(90000)) / base), base
            packets += v.encode(frame)
        packets += v.encode(None)
        for t, a in sound:
            rate, samples = t["rate"], t["samples"]
            step = a.codec_context.frame_size or 1024
            shift = round((start + t.get("delay", 0.0)) * rate)
            for n in range(0, samples.shape[1], step):
                if any(h0 <= n / rate < h1 for h0, h1 in t.get("holes", ())):
                    continue
                part = np.ascontiguousarray(samples[:, n : n + step])
                f = av.AudioFrame.from_ndarray(part, "fltp", LAYOUTS[len(samples)])
                f.sample_rate, f.pts, f.time_base = rate, n + shift, Fraction(1, rate)
                if a.codec_context.format.name != "fltp":
                    f = av.AudioResampler(a.codec_context.format.name, f.layout.name, rate).resample(f)[0]
                    f.pts, f.time_base = n + shift, Fraction(1, rate)
                packets += a.encode(f)
            packets += a.encode(None)
        for p in sorted(packets, key=lambda p: float((p.dts if p.dts is not None else p.pts) * p.time_base)):
            out.mux(p)
        if chapters:
            out.set_chapters([{"id": n, "start": round(a * 1000), "end": round(b * 1000),
                               "time_base": Fraction(1, 1000), "metadata": {"title": name}}
                              for n, (a, b, name) in enumerate(chapters)])
    return path


def onsets(samples: np.ndarray, rate: int, level: float = CLICK * 0.4, apart: float = 0.03) -> list[float]:
    """Seconds at which something loud begins, in samples by channels."""
    loud = np.flatnonzero(np.abs(samples).max(1) >= level)
    return [float(n) / rate for k, n in enumerate(loud) if not k or n - loud[k - 1] > apart * rate]
