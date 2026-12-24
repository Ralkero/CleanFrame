"""Test footage with a known clean version."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from fractions import Fraction
from pathlib import Path

import av
import cv2
import numpy as np


def texture(height: int, width: int, seed: int = 0) -> np.ndarray:
    """A detailed, natural-looking still: soft colour fields, fine grain, and hard-edged shapes."""
    rng = np.random.default_rng(seed)
    out = np.zeros((height, width, 3), np.float32)
    for cells, strength in ((4, 90), (12, 50), (40, 30), (160, 16)):
        noise = rng.normal(size=(max(2, cells * height // width), cells, 3)).astype(np.float32)
        out += cv2.resize(noise, (width, height), interpolation=cv2.INTER_CUBIC) * strength
    out += 118
    for _ in range(60):
        colour = rng.uniform(20, 235, 3).tolist()
        x, y = int(rng.integers(width)), int(rng.integers(height))
        size = int(rng.integers(height // 40, height // 8))
        if rng.random() < 0.5:
            cv2.circle(out, (x, y), size, colour, -1, cv2.LINE_AA)
        else:
            cv2.rectangle(out, (x, y), (x + size * 2, y + size), colour, -1)
    return np.clip(out, 0, 255).astype(np.uint8)


def moving_camera(n: int, height: int, width: int, *, speed: float = 3.0, zoom: float = 0.0008, shake: float = 0.6,
                  seed: int = 0) -> np.ndarray:
    """A camera panning over a textured scene with a slight zoom and hand shake, and one object crossing."""
    rng = np.random.default_rng(seed + 1)
    margin = int(abs(speed) * n + 80)
    scene = texture(height + 160, width + margin + 80, seed)
    drift = np.cumsum(rng.normal(0, shake, (n, 2)), 0) * 0.3
    frames = np.empty((n, height, width, 3), np.uint8)
    for i in range(n):
        s = 1 + zoom * i
        x, y = 40 + speed * i + drift[i, 0], 60 + drift[i, 1]
        m = np.array([[1 / s, 0, x + width / 2 * (1 - 1 / s)], [0, 1 / s, y + height / 2 * (1 - 1 / s)]])
        frames[i] = cv2.warpAffine(scene, m, (width, height), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
        cx = int(width * (0.1 + 0.8 * i / max(1, n - 1)))
        cv2.circle(frames[i], (cx, int(height * 0.8)), height // 14, (225, 60, 50), -1, cv2.LINE_AA)
    return frames


def caption(height: int, width: int, text: str = "SAMPLE CAPTION 12:34", *, y: float = 0.88, scale: float = 1.0,
            outline: bool = True, shadow: bool = False, opacity: float = 1.0) -> tuple[np.ndarray, np.ndarray]:
    """Text as an overlay: ``colour`` and ``alpha``, both float32 in 0..1."""
    size = height / 480 * 1.25 * scale
    thick = max(1, round(size * 2))
    (tw, _), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, size, thick)
    at = ((width - tw) // 2, int(height * y))
    edge = np.zeros((height, width), np.float32)
    fill = np.zeros((height, width), np.float32)
    if shadow:
        off = max(2, thick)
        cv2.putText(edge, text, (at[0] + off, at[1] + off), cv2.FONT_HERSHEY_SIMPLEX, size, 0.7, thick, cv2.LINE_AA)
        edge = cv2.GaussianBlur(edge, (0, 0), max(1.0, thick * 0.6))
    if outline:
        ring = np.zeros_like(edge)
        cv2.putText(ring, text, at, cv2.FONT_HERSHEY_SIMPLEX, size, 1.0, thick + max(2, thick), cv2.LINE_AA)
        edge = np.maximum(edge, ring)
    cv2.putText(fill, text, at, cv2.FONT_HERSHEY_SIMPLEX, size, 1.0, thick, cv2.LINE_AA)
    alpha = np.maximum(edge, fill) * opacity
    return np.repeat((fill / np.maximum(np.maximum(edge, fill), 1e-6))[..., None], 3, -1), alpha


def overlay(frames: np.ndarray, colour: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    a = alpha[..., None]
    return np.stack([np.rint(f * (1 - a) + colour * 255 * a).astype(np.uint8) for f in frames])


def brush_over(alpha: np.ndarray, margin: int = 4) -> np.ndarray:
    """What a person would paint: a band covering the text, not its exact outline."""
    ys, xs = np.nonzero(alpha > 0.02)
    mask = np.zeros(alpha.shape, bool)
    mask[max(0, ys.min() - margin) : ys.max() + margin, max(0, xs.min() - margin) : xs.max() + margin] = True
    return mask


def write_video(path: Path, frames: np.ndarray, *, fps: int = 30, pts: list[int] | None = None, codec: str = "libx264",
                pix_fmt: str = "yuv420p", options: dict | None = None, audio: bool = True, rotation: int = 0,
                sar: Fraction | None = None, color: tuple[int, int, int, int] | None = None,
                time_base: Fraction | None = None, metadata: dict | None = None) -> Path:
    """Save frames with a tone as audio. ``pts`` in ``time_base`` units makes variable frame rate footage."""
    tb = time_base or Fraction(1, fps)
    with av.open(str(path), "w") as out:
        v = out.add_stream(codec, rate=fps, options=options or {"crf": "12", "g": "30"})
        v.width, v.height, v.pix_fmt = frames.shape[2], frames.shape[1], pix_fmt
        v.codec_context.time_base = v.time_base = tb
        if sar:
            v.codec_context.sample_aspect_ratio = sar
        if color:
            ctx = v.codec_context
            ctx.color_primaries, ctx.color_trc, ctx.colorspace, ctx.color_range = color
        if rotation:
            v.set_display_rotation(rotation)
        out.metadata.update(metadata or {})
        a = None
        if audio:
            a = out.add_stream("libopus" if path.suffix == ".webm" else "aac", rate=48000)
            a.layout = "stereo"
        times = pts if pts is not None else list(range(len(frames)))
        for i, f in zip(times, frames, strict=True):
            frame = av.VideoFrame.from_ndarray(f, format="rgb24").reformat(format=pix_fmt)
            frame.pts, frame.time_base = i, tb
            for p in v.encode(frame):
                out.mux(p)
        for p in v.encode(None):
            out.mux(p)
        if a is not None:
            total = int(float(times[-1] * tb + Fraction(1, fps)) * 48000)
            for k in range(0, total, 960):
                n = np.arange(k, min(k + 960, total))
                tone = (0.2 * np.sin(2 * np.pi * 440 * n / 48000)).astype(np.float32)
                af = av.AudioFrame.from_ndarray(np.stack([tone, tone]), format="fltp", layout="stereo")
                af.sample_rate, af.pts, af.time_base = 48000, k, Fraction(1, 48000)
                for p in a.encode(af):
                    out.mux(p)
            for p in a.encode(None):
                out.mux(p)
    return path


def read_rgb(path: Path) -> np.ndarray:
    with av.open(str(path)) as c:
        return np.stack([f.to_ndarray(format="rgb24") for f in c.decode(video=0)])


def animation(n: int, height: int, width: int, *, seed: int = 0, cut: int | None = None) -> Iterator[np.ndarray]:
    """Drawn-animation footage, one frame at a time: flat colours, ink outlines, and hair strands a few pixels wide
    that sway over a slowly panning background. From frame ``cut`` on it is a different shot."""
    unit = height / 1080
    for shot, (first, last) in enumerate(((0, cut or n), (cut or n, n))):
        if first == last:
            continue
        rng = np.random.default_rng(seed + 100 * shot)
        wide = width + int(6 * unit * (last - first)) + 8
        top, bottom = rng.uniform(90, 240, 3), rng.uniform(60, 200, 3)
        ramp = np.linspace(0, 1, height, dtype=np.float32)[:, None, None]
        scene = np.rint(np.repeat(top * (1 - ramp) + bottom * ramp, wide, 1)).astype(np.uint8)
        ink = (32, 26, 38)
        for _ in range(wide // max(1, int(90 * unit))):
            x, y, r = int(rng.integers(wide)), int(rng.integers(height)), int(rng.uniform(30, 130) * unit)
            colour = rng.uniform(70, 250, 3).tolist()
            for fill, thick in ((colour, -1), (ink, max(1, round(3 * unit)))):
                cv2.ellipse(scene, (x, y), (r, int(r * 0.6)), 0, 0, 360, fill, thick, cv2.LINE_AA)
        roots = np.sort(rng.uniform(0, width, 60))
        lengths, phases = rng.uniform(0.5, 1.0, 60) * height, rng.uniform(0, 6.28, 60)
        t = np.linspace(0, 1, 40)
        for i in range(last - first):
            x = int(i * 5 * unit)
            frame = scene[:, x : x + width].copy()
            for root, length, phase in zip(roots, lengths, phases, strict=True):
                sway = np.sin(i / 11 + phase) * 60 * unit * t**2 + np.sin(t * 5 + phase) * 26 * unit
                points = np.stack([root + sway + 3 * unit * i * t, t * length], -1)
                cv2.polylines(frame, [np.rint(points * 16).astype(np.int32)], False, ink, max(1, round(1.6 * unit)),
                              cv2.LINE_AA, 4)
            yield frame


def write_frames(path: Path, frames: Iterable[np.ndarray], *, fps: int = 24, crf: int = 14) -> Path:
    """Like ``write_video`` without audio, for footage too large to hold in memory."""
    with av.open(str(path), "w") as out:
        v = None
        for i, f in enumerate(frames):
            if v is None:
                v = out.add_stream("libx264", rate=fps, options={"crf": str(crf), "g": "48", "preset": "fast"})
                v.height, v.width, v.pix_fmt = *f.shape[:2], "yuv420p"
            frame = av.VideoFrame.from_ndarray(f, format="rgb24").reformat(format="yuv420p")
            frame.pts = i
            out.mux(v.encode(frame))
        out.mux(v.encode(None))
    return path
