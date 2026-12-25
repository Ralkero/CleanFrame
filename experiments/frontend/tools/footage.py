"""Makes the test footage for the frontend comparison: drawn animation with unwanted fine lettering on top.

    python experiments/frontend/tools/footage.py [--out build/p14/media] [--only NAME ...]

Everything is generated, so screenshots and measurements can be published and repeated. A beep and a white square mark
every full second, which makes sound that is out of step visible and audible.
"""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction
from pathlib import Path

import av
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ASSETS = Path(__file__).parents[1] / "assets"
SHOT = 5.0  # Seconds per shot.
CLIPS = {  # Height, frame rate, frames, sound.
    "1080p24": (1080, 24, 480, True),
    "1080p60": (1080, 60, 600, True),
    "1440p24": (1440, 24, 240, True),
    "4k24": (2160, 24, 480, True),
    "4k60": (2160, 60, 600, False),
    "vfr1080": (1080, 24, 300, True),
    "long1080p24": (1080, 24, 6190, True),
}
INK = (30, 24, 40)
SKIES = [((250, 205, 150), (240, 120, 110)), ((120, 180, 235), (225, 240, 250)), ((28, 30, 70), (110, 70, 130)),
         ((150, 215, 200), (250, 240, 200)), ((250, 170, 190), (255, 235, 210)), ((60, 90, 130), (190, 170, 190))]


def ridge(width: int, rng, rough: float) -> np.ndarray:
    x = np.linspace(0, 1, width)
    return sum(np.sin(x * k * 6.28 + rng.uniform(0, 6.28)) * rough / k for k in (1, 2, 3, 5, 8, 13))


class Shot:
    """Still layers that slide at different speeds, with a figure whose hair sways in front."""

    def __init__(self, number: int, height: int, width: int) -> None:
        rng = np.random.default_rng(number * 7 + 3)
        self.h, self.w, self.u = height, width, height / 1080
        top, low = SKIES[number % len(SKIES)]
        t = np.linspace(0, 1, height, dtype=np.float32)[:, None, None]
        self.sky = np.repeat(np.float32(top) * (1 - t) + np.float32(low) * t, width, 1).astype(np.uint8)
        cv2.circle(self.sky, (int(width * rng.uniform(.15, .85)), int(height * rng.uniform(.15, .4))),
                   int(90 * self.u), (255, 250, 230), -1, cv2.LINE_AA)
        self.layers = []
        base = np.float32(low)
        for k in range(4):
            wide = int(width * 1.5)
            line = height * (.5 + .11 * k) + ridge(wide, rng, height * .06)
            colour = (base * (.78 - .17 * k) + np.float32([10, 26, 40]) * (.3 * k)).clip(0, 255)
            pic = np.zeros((height, wide, 3), np.uint8)
            alpha = np.zeros((height, wide), np.uint8)
            pts = np.stack([np.arange(wide), line], -1)
            pts = np.concatenate([pts, [[wide, height], [0, height]]])
            cv2.fillPoly(alpha, [pts.astype(np.int32)], 255, cv2.LINE_AA)
            pic[:] = colour
            for _ in range(26 if k > 1 else 0):  # Trees, outlined in ink.
                x = int(rng.integers(wide))
                y, s = int(line[x]), int(rng.uniform(30, 80) * self.u * (1 + k * .3))
                tri = np.array([[x - s // 2, y + 4], [x, y - 2 * s], [x + s // 2, y + 4]])
                shade = (colour * rng.uniform(.6, 1.15)).clip(0, 255).tolist()
                for img, c in ((pic, shade), (alpha, 255)):
                    cv2.fillPoly(img, [tri], c, cv2.LINE_AA)
                cv2.polylines(pic, [tri], True, INK, max(1, round(2 * self.u)), cv2.LINE_AA)
            cv2.polylines(pic, [pts[:-2].astype(np.int32)], False, INK, max(1, round(3 * self.u)), cv2.LINE_AA)
            self.layers.append((pic, alpha, 14 * (k + 1) * self.u))
        self.n = 90
        self.roots = np.sort(rng.uniform(-.13, .16, self.n))
        self.length, self.phase = rng.uniform(.45, .85, self.n) * height, rng.uniform(0, 6.28, self.n)
        hue = int(rng.integers(180))
        self.hair = cv2.cvtColor(np.uint8([[[hue, 150, 190]]]), cv2.COLOR_HSV2RGB)[0, 0].tolist()
        self.face = int(width * rng.uniform(.4, .6))

    def frame(self, t: float) -> np.ndarray:
        out = self.sky.copy()
        for pic, alpha, speed in self.layers:
            x = int(speed * t * 2)
            a, part = alpha[:, x : x + self.w], pic[:, x : x + self.w]
            top = int(np.argmax(a.any(1)))
            blend = a[top:, :, None].astype(np.uint16)
            out[top:] = ((out[top:] * (255 - blend) + part[top:] * blend + 127) // 255).astype(np.uint8)
        u, cx, cy = self.u, self.face, int(self.h * .47)
        p = np.linspace(0, 1, 36)

        def strand(root, length, phase, colour, thick) -> None:
            sway = np.sin(t * 2.1 + phase * .3) * 60 * u * p**2 + np.sin(p * 5 + phase) * 16 * u
            y = cy - 235 * u * np.sqrt(max(.05, 1 - (root / .175) ** 2)) + p * length
            x = cx + root * self.w * (1 + p * .5) + sway
            cv2.polylines(out, [np.rint(np.stack([x, y], -1) * 16).astype(np.int32)], False, colour,
                          max(1, round(thick * u)), cv2.LINE_AA, 4)

        for r, n, f in zip(self.roots, self.length, self.phase, strict=True):
            strand(r, n, f, self.hair, 26)
        cv2.ellipse(out, (cx, cy), (int(120 * u), int(165 * u)), 0, 0, 360, (250, 222, 205), -1, cv2.LINE_AA)
        cv2.ellipse(out, (cx, cy), (int(120 * u), int(165 * u)), 0, 0, 360, INK, max(1, round(3 * u)), cv2.LINE_AA)
        for s in (-1, 1):
            blink = 4 if (t % 2.5) < .12 else 26
            cv2.ellipse(out, (cx + int(s * 48 * u), cy + int(8 * u)), (int(18 * u), int(blink * u)), 0, 0, 360,
                        (70, 60, 120), -1, cv2.LINE_AA)
            cv2.circle(out, (cx + int(s * 48 * u) + int(6 * u), cy), max(1, int(6 * u)), (255, 255, 255), -1, cv2.LINE_AA)
        cv2.ellipse(out, (cx, cy + int(80 * u)), (int(24 * u), int(9 * u)), 0, 0, 180, INK, max(1, round(3 * u)),
                    cv2.LINE_AA)
        for r, n, f in zip(self.roots[::2], self.length[::2], self.phase[::2], strict=True):  # Fine strands, in front.
            strand(r * 1.05, n, f + 1, INK, 1.6)
            strand(r, n * .4, f + 2, self.hair, 7)
        return out


def lettering(height: int, width: int) -> tuple[np.ndarray, np.ndarray, list[tuple[int, int, int, int]]]:
    """Unwanted text as colour and alpha, and the box around each piece."""
    u = height / 1080
    pic, boxes = Image.new("RGBA", (width, height)), []
    draw = ImageDraw.Draw(pic)
    for text, x, y, size, ink in (("SAMPLE RELEASE  ·  example.test", .5, .84, 58, 5),
                                  ("©  Sample Studio", .86, .06, 30, 3),
                                  ("Episode 04 — The Quiet Hill", .16, .08, 34, 3)):
        font = ImageFont.truetype(str(ASSETS / "Inter-SemiBold.ttf"), round(size * u))
        place = {"font": font, "anchor": "mm", "stroke_width": max(1, round(ink * u))}
        at = (x * width, y * height)
        draw.text(at, text, fill=(255, 255, 255, 235), stroke_fill=(20, 16, 30, 235), **place)
        boxes.append(tuple(round(v) for v in draw.textbbox(at, text, **place)))
    data = np.asarray(pic)
    return data[..., :3], data[..., 3], boxes


def frames(height: int, times: np.ndarray, *, text: bool = True) -> Iterator[np.ndarray]:
    width = height * 16 // 9
    colour, alpha, _ = lettering(height, width)
    rows, columns = np.flatnonzero(alpha.any(1)), np.flatnonzero(alpha.any(0))
    part = np.s_[rows[0] : rows[-1] + 1, columns[0] : columns[-1] + 1]
    shot, number = None, -1
    mark = height // 40
    a, c = alpha[part][..., None].astype(np.uint16), colour[part].astype(np.uint16)
    for t in times:
        if int(t / SHOT) != number:
            number = int(t / SHOT)
            shot = Shot(number, height, width)
        f = shot.frame(t - number * SHOT)
        if text:
            f[part] = ((f[part] * (255 - a) + c * a + 127) // 255).astype(np.uint8)
        if t % 1 < .1:
            f[-2 * mark : -mark, mark : 2 * mark] = 255
        yield f


def schedule(name: str) -> tuple[np.ndarray, Fraction]:
    """Frame times in ticks, and the tick."""
    _, fps, n, _ = CLIPS[name]
    if name != "vfr1080":
        return np.arange(n), Fraction(1, fps)
    gaps = np.concatenate([np.full(75, 42), np.full(75, 33), np.tile([33, 50, 17], 25), np.full(75, 83)])
    return np.concatenate([[0], np.cumsum(gaps)])[:n], Fraction(1, 1000)


def make(out: Path, name: str) -> str:
    cv2.setNumThreads(2)
    height, fps, _, sound = CLIPS[name]
    path = out / f"{name}.mp4"
    if path.exists():
        return f"{name}: already there"
    ticks, base = schedule(name)
    times = ticks * float(base)
    partial = path.with_suffix(".part.mp4")
    with av.open(str(partial), "w") as box:
        v = box.add_stream("libx264", rate=fps, options={"crf": "16", "g": str(2 * fps), "preset": "veryfast"})
        v.width, v.height, v.pix_fmt = height * 16 // 9, height, "yuv420p"
        v.codec_context.time_base = v.time_base = base
        a = None
        if sound:
            a = box.add_stream("aac", rate=48000)
            a.layout = "stereo"
        for tick, f in zip(ticks, frames(height, times), strict=True):
            frame = av.VideoFrame.from_ndarray(f, format="rgb24").reformat(format="yuv420p", dst_colorspace="ITU709")
            frame.pts, frame.time_base = int(tick), base
            box.mux(v.encode(frame))
        box.mux(v.encode(None))
        if a is not None:
            total = int((times[-1] + 1 / fps) * 48000)
            for k in range(0, total, 1024):
                s = np.arange(k, min(k + 1024, total)) / 48000
                tone = .05 * np.sin(6.2832 * 220 * s) + .3 * np.sin(6.2832 * 880 * s) * (s % 1 < .06)
                af = av.AudioFrame.from_ndarray(np.stack([tone, tone]).astype(np.float32), format="fltp", layout="stereo")
                af.sample_rate, af.pts, af.time_base = 48000, k, Fraction(1, 48000)
                box.mux(a.encode(af))
            box.mux(a.encode(None))
    partial.replace(path)
    return f"{name}: {len(ticks)} frames, {path.stat().st_size / 2**20:.0f} MB"


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=Path(__file__).parents[3] / "build/p14/media")
    p.add_argument("--only", nargs="*", choices=CLIPS, default=list(CLIPS))
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(4) as pool:
        for line in pool.map(make, [args.out] * len(args.only), args.only):
            print(line, flush=True)


if __name__ == "__main__":
    main()
