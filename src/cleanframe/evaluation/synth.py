"""Test footage with a known clean version."""

from __future__ import annotations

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
