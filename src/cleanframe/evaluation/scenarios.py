"""Sixteen made-up videos with something to remove, for which the picture underneath is known.

Each is drawn by this file from numbers alone: no footage of anybody is used, and the same seed gives the same
video on every computer. ``truth`` is the video as it should look after removal, ``source`` is that video with the
overlay on it, and ``layers`` is what a person would paint. Sizes are given in pixels and everything scales with the
height, so the same scene exists at 180 lines for a quick test and at 2160 for a long one.

See docs/VISUAL_REGRESSION.md for what each one is there to catch.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import cv2
import numpy as np

from . import synth


@dataclass
class Layer:
    name: str
    paint: np.ndarray  # bool, H × W: what the person painted.
    start: int
    stop: int
    protect: np.ndarray | None = None  # bool: pixels that must stay exactly as they are.


@dataclass
class Scenario:
    id: str
    title: str
    why: str  # What it is there to catch.
    truth: np.ndarray  # T × H × W × 3, uint8: without the overlay.
    source: np.ndarray  # With it.
    layers: list[Layer]
    cuts: list[int] = field(default_factory=list)  # The first frame of each new shot.
    covered: np.ndarray | None = None  # bool, T × H × W: where the overlay changed the picture.

    def __post_init__(self) -> None:
        if self.covered is None:
            self.covered = np.abs(self.truth.astype(np.int16) - self.source).max(-1) > 0


# -- backgrounds
def _unit(height: int) -> float:
    return height / 1080


def flat_shapes(n: int, h: int, w: int, seed: int) -> np.ndarray:
    """Drawn animation without outlines: a few areas of one colour each, moving slowly."""
    rng, u = np.random.default_rng(seed), _unit(h)
    back = rng.uniform(60, 230, 3)
    shapes = [(rng.uniform(0, w), rng.uniform(0, h), rng.uniform(120, 420) * u, rng.uniform(-3, 3) * u,
               rng.uniform(-1.5, 1.5) * u, rng.uniform(40, 250, 3).tolist()) for _ in range(9)]
    out = np.empty((n, h, w, 3), np.uint8)
    for i in range(n):
        frame = np.full((h, w, 3), back, np.uint8)
        for x, y, r, dx, dy, colour in shapes:
            cv2.ellipse(frame, (int(x + dx * i), int(y + dy * i)), (int(r), int(r * 0.7)), 0, 0, 360, colour, -1,
                        cv2.LINE_AA)
        out[i] = frame
    return out


def linework(n: int, h: int, w: int, seed: int) -> np.ndarray:
    """Pale paper with thin ink lines in every direction that drift, so that lines cross whatever is put on top."""
    rng, u = np.random.default_rng(seed), _unit(h)
    paper = rng.uniform(205, 240, 3)
    lines = [(rng.uniform(-0.2, 1.2, 2) * (w, h), rng.uniform(-0.2, 1.2, 2) * (w, h), rng.uniform(-2, 2, 2) * u,
              max(1, round(rng.uniform(1.2, 3.2) * u)), rng.uniform(10, 70, 3).tolist()) for _ in range(70)]
    out = np.empty((n, h, w, 3), np.uint8)
    for i in range(n):
        frame = np.full((h, w, 3), paper, np.uint8)
        for a, b, move, thick, ink in lines:
            p, q = a + move * i, b + move * i
            cv2.line(frame, tuple(np.rint(p * 16).astype(int)), tuple(np.rint(q * 16).astype(int)), ink, thick,
                     cv2.LINE_AA, 4)
        out[i] = frame
    return out


def hair(n: int, h: int, w: int, seed: int) -> np.ndarray:
    return np.stack(list(synth.animation(n, h, w, seed=seed)))


def saturated(n: int, h: int, w: int, seed: int, shots: int = 4) -> tuple[np.ndarray, list[int]]:
    """Shots in strong, pure colours, each unlike the one before."""
    rng, u = np.random.default_rng(seed), _unit(h)
    hues = (rng.permutation(shots) * (180 // shots) + rng.integers(0, 20)) % 180
    edges = [round(n * k / shots) for k in range(shots + 1)]
    out = np.empty((n, h, w, 3), np.uint8)
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    for k in range(shots):
        blobs = [(rng.uniform(0, w), rng.uniform(0, h), rng.uniform(100, 300) * u, rng.uniform(-4, 4) * u,
                  int((hues[k] + rng.integers(60, 120)) % 180)) for _ in range(6)]
        for i in range(edges[k], edges[k + 1]):
            t = i - edges[k]
            hsv = np.empty((h, w, 3), np.uint8)
            hsv[..., 0] = (hues[k] + (xs + 3 * u * t) / w * 24) % 180
            hsv[..., 1] = 255
            hsv[..., 2] = np.clip(150 + 90 * np.sin((ys + xs) / (160 * u) + t / 9), 0, 255)
            frame = cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)
            for x, y, r, dx, hue in blobs:
                colour = cv2.cvtColor(np.uint8([[[hue, 255, 255]]]), cv2.COLOR_HSV2RGB)[0, 0].tolist()
                cv2.circle(frame, (int(x + dx * t), int(y)), int(r), colour, -1, cv2.LINE_AA)
            out[i] = frame
    return out, edges[1:-1]


def textured(n: int, h: int, w: int, seed: int, speed: float = 3.0, shake: float = 0.6) -> np.ndarray:
    """What a camera sees: a detailed surface, panned and slightly zoomed, with one thing crossing."""
    u = _unit(h)
    return synth.moving_camera(n, h, w, speed=speed * u, shake=shake * u, seed=seed)


def fabric(n: int, h: int, w: int, seed: int) -> np.ndarray:
    """A weave that ripples, as cloth does: fine repeating detail that moves a little everywhere."""
    rng, u = np.random.default_rng(seed), _unit(h)
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    warp, weft = rng.uniform(40, 220, 3), rng.uniform(40, 220, 3)
    pitch = max(3.0, 9 * u)
    out = np.empty((n, h, w, 3), np.uint8)
    for i in range(n):
        dx = 7 * u * np.sin(ys / (90 * u) + i / 6) + 3 * u * np.sin(xs / (140 * u) - i / 9)
        dy = 6 * u * np.sin(xs / (110 * u) + i / 7)
        a = 0.5 + 0.5 * np.sin((xs + dx) * (2 * np.pi / pitch))
        b = 0.5 + 0.5 * np.sin((ys + dy) * (2 * np.pi / pitch))
        over = ((np.floor((xs + dx) / pitch) + np.floor((ys + dy) / pitch)) % 2).astype(np.float32)
        mix = (over * a + (1 - over) * b)[..., None]
        shade = (0.75 + 0.25 * np.sin((xs + ys) / (300 * u) + i / 12))[..., None]
        out[i] = np.clip((warp * mix + weft * (1 - mix)) * shade, 0, 255).astype(np.uint8)
    return out


def two_shots(n: int, h: int, w: int, seed: int) -> tuple[np.ndarray, list[int]]:
    cut = n // 2
    return np.concatenate([textured(cut, h, w, seed), flat_shapes(n - cut, h, w, seed + 7)]), [cut]


def fade(n: int, h: int, w: int, seed: int) -> np.ndarray:
    """One shot dissolving into another over the middle third. There is no single frame where it changes."""
    a, b = textured(n, h, w, seed), textured(n, h, w, seed + 31, speed=-2.0)
    first, last = n // 3, n - n // 3
    weights = np.clip((np.arange(n) - first) / max(1, last - first), 0, 1)[:, None, None, None]
    return np.rint(a * (1 - weights) + b * weights).astype(np.uint8)


# -- overlays
def _band(alpha: np.ndarray, margin: int) -> np.ndarray:
    return synth.brush_over(alpha, margin)


def _logo(h: int, w: int, box: tuple[float, float, float, float], text: str, opacity: float = 1.0):
    """A filled box with letters in it. ``box`` is x, y, width, height as parts of the picture."""
    x, y, bw, bh = (round(v * s) for v, s in zip(box, (w, h, w, h), strict=True))
    alpha = np.zeros((h, w), np.float32)
    alpha[y : y + bh, x : x + bw] = opacity
    colour = np.zeros((h, w, 3), np.float32)
    colour[y : y + bh, x : x + bw] = (0.08, 0.1, 0.35)
    size = bh / 60
    thick = max(1, round(size * 2))
    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_DUPLEX, size, thick)
    cv2.putText(colour, text, (x + (bw - tw) // 2, y + (bh + th) // 2), cv2.FONT_HERSHEY_DUPLEX, size,
                (1.0, 0.95, 0.3), thick, cv2.LINE_AA)
    paint = np.zeros((h, w), bool)
    m = max(2, round(4 * _unit(h)))
    paint[max(0, y - m) : y + bh + m, max(0, x - m) : x + bw + m] = True
    return colour, alpha, paint


def _with_caption(title: str, ident: str, why: str, truth: np.ndarray, cuts: list[int] | None = None,
                  **caption) -> Scenario:
    n, h, w = truth.shape[:3]
    colour, alpha = synth.caption(h, w, **caption)
    return Scenario(ident, title, why, truth, synth.overlay(truth, colour, alpha),
                    [Layer("Caption", _band(alpha, max(3, round(6 * _unit(h)))), 0, n)], cuts or [])


# -- the sixteen
def flat_colour(n: int, h: int, w: int, seed: int = 0) -> Scenario:
    return _with_caption("Flat-colour animation", "flat_colour",
                         "Large areas of one colour: any wrong shade or leftover edge shows at once.",
                         flat_shapes(n, h, w, seed + 1))


def lines_through_text(n: int, h: int, w: int, seed: int = 0) -> Scenario:
    return _with_caption("Fine linework crossing text", "lines_through_text",
                         "Thin drawn lines pass under the text and have to continue on the other side.",
                         linework(n, h, w, seed + 2), y=0.5)


def hair_strands(n: int, h: int, w: int, seed: int = 0) -> Scenario:
    return _with_caption("Fine hair-like strands", "hair_strands",
                         "Strands a pixel or two wide that sway: they must not turn into a smear or flicker.",
                         hair(n, h, w, seed + 3), y=0.55)


def saturated_cuts(n: int, h: int, w: int, seed: int = 0) -> Scenario:
    truth, cuts = saturated(n, h, w, seed + 4)
    return _with_caption("Highly saturated scene transitions", "saturated_cuts",
                         "Shots in pure colours follow each other: colour from one shot in the next is plain to see.",
                         truth, cuts)


def live_texture(n: int, h: int, w: int, seed: int = 0) -> Scenario:
    return _with_caption("Live-action-style textured background", "live_texture",
                         "Detail as a camera records it, moving slowly: the usual case.", textured(n, h, w, seed + 5))


def moving_fabric(n: int, h: int, w: int, seed: int = 0) -> Scenario:
    truth = fabric(n, h, w, seed + 6)
    colour, alpha, paint = _logo(h, w, (0.06, 0.07, 0.2, 0.13), "TV 5")
    return Scenario("moving_fabric", "Fabric-like moving texture",
                    "A fine repeating pattern that ripples: repeats make wrong guesses look plausible and shimmer.",
                    truth, synth.overlay(truth, colour, alpha), [Layer("Logo", paint, 0, n)])


def small_letters(n: int, h: int, w: int, seed: int = 0) -> Scenario:
    """Each letter is painted by itself, close to its outline, instead of one band over the whole line."""
    truth = textured(n, h, w, seed + 7)
    colour, alpha = synth.caption(h, w, "small letters, each alone", scale=0.6, y=0.3)
    grown = cv2.dilate((alpha > 0.02).astype(np.uint8), np.ones((3, 3), np.uint8),
                       iterations=max(1, round(2 * _unit(h)))) > 0
    return Scenario("small_letters", "Small individually masked letters",
                    "Many small separate holes with thin gaps of real picture between them.",
                    truth, synth.overlay(truth, colour, alpha), [Layer("Letters", grown, 0, n)])


def big_logo(n: int, h: int, w: int, seed: int = 0) -> Scenario:
    truth = textured(n, h, w, seed + 8)
    colour, alpha, paint = _logo(h, w, (0.62, 0.08, 0.3, 0.24), "CHANNEL")
    return Scenario("big_logo", "Large opaque rectangular logo",
                    "A large hole with nothing of the picture left in it: the engine has to bring it from elsewhere.",
                    truth, synth.overlay(truth, colour, alpha), [Layer("Logo", paint, 0, n)])


def translucent(n: int, h: int, w: int, seed: int = 0) -> Scenario:
    truth = textured(n, h, w, seed + 9)
    colour, alpha, paint = _logo(h, w, (0.07, 0.72, 0.26, 0.16), "LIVE", opacity=0.5)
    return Scenario("translucent", "Semi-transparent overlay",
                    "The picture shows through the overlay. It is removed like any other; nothing is 'un-mixed'.",
                    truth, synth.overlay(truth, colour, alpha), [Layer("Overlay", paint, 0, n)])


def moving_background(n: int, h: int, w: int, seed: int = 0) -> Scenario:
    return _with_caption("Moving background", "moving_background",
                         "A steady pan: what is hidden now was visible a moment ago, which good engines use.",
                         textured(n, h, w, seed + 10, speed=7.0))


def fast_camera(n: int, h: int, w: int, seed: int = 0) -> Scenario:
    return _with_caption("Fast camera motion", "fast_camera",
                         "The picture moves a long way between frames, with shake: motion is hard to follow.",
                         textured(n, h, w, seed + 11, speed=22.0, shake=3.0))


def hard_cut(n: int, h: int, w: int, seed: int = 0) -> Scenario:
    truth, cuts = two_shots(n, h, w, seed + 12)
    return _with_caption("Hard scene transition", "hard_cut",
                         "Two unrelated shots: nothing of one may appear in the other.", truth, cuts)


def gradual_fade(n: int, h: int, w: int, seed: int = 0) -> Scenario:
    return _with_caption("Gradual fade", "gradual_fade",
                         "One shot dissolves into another, so there is no cut to respect and brightness changes.",
                         fade(n, h, w, seed + 13))


def several_areas(n: int, h: int, w: int, seed: int = 0) -> Scenario:
    truth = textured(n, h, w, seed + 14)
    source, layers = truth, []
    for name, box, text, (a, b) in (("Logo", (0.05, 0.06, 0.16, 0.1), "ONE", (0, n)),
                                    ("Clock", (0.8, 0.06, 0.15, 0.08), "12:34", (0, n // 2)),
                                    ("Banner", (0.3, 0.84, 0.4, 0.09), "NEWS BAR", (n // 4, n - n // 4))):
        colour, alpha, paint = _logo(h, w, box, text)
        source = np.concatenate([source[:a], synth.overlay(source[a:b], colour, alpha), source[b:]])
        layers.append(Layer(name, paint, a, b))
    return Scenario("several_areas", "Multiple independent masked areas",
                    "Three areas far apart, each for its own time: they must not disturb each other.",
                    truth, source, layers)


def overlapping(n: int, h: int, w: int, seed: int = 0) -> Scenario:
    """Two areas painted side by side. Once each is widened by its expansion, they overlap."""
    truth = textured(n, h, w, seed + 15)
    one = _logo(h, w, (0.3, 0.4, 0.2, 0.12), "LEFT")
    gap = 2 / w  # Two pixels between the paint of one and of the other.
    x = 0.3 + 0.2 + 2 * max(2, round(4 * _unit(h))) / w + gap
    two = _logo(h, w, (x, 0.44, 0.2, 0.12), "RIGHT")
    source = synth.overlay(synth.overlay(truth, one[0], one[1]), two[0], two[1])
    return Scenario("overlapping", "Overlapping effective masks",
                    "Two areas whose widened edges run into each other: the seam between them is the test.",
                    truth, source, [Layer("Left", one[2], 0, n), Layer("Right", two[2], 0, n)])


def protected(n: int, h: int, w: int, seed: int = 0) -> Scenario:
    """Something that has to stay, right beside what goes. The person paints over both and protects the first."""
    truth = textured(n, h, w, seed + 16).copy()
    u = _unit(h)
    centre, radius = (round(w * 0.36), round(h * 0.5)), round(46 * u)
    for frame in truth:  # A sign that belongs to the picture.
        cv2.circle(frame, centre, radius, (235, 40, 40), -1, cv2.LINE_AA)
        cv2.circle(frame, centre, radius // 2, (250, 250, 250), -1, cv2.LINE_AA)
    colour, alpha, _ = _logo(h, w, (0.4, 0.44, 0.24, 0.12), "REMOVE")
    paint = np.zeros((h, w), bool)
    paint[round(h * 0.42) : round(h * 0.58), round(w * 0.3) : round(w * 0.66)] = True
    keep = np.zeros((h, w), np.uint8)
    cv2.circle(keep, centre, radius + max(2, round(3 * u)), 255, -1)
    return Scenario("protected", "Protected region adjacent to a reconstructed area",
                    "Protected pixels must stay bit for bit, and the repair must meet them without a seam.",
                    truth, synth.overlay(truth, colour, alpha), [Layer("Banner", paint, 0, n, keep > 0)])


SCENARIOS: dict[str, Callable[..., Scenario]] = {f.__name__: f for f in (
    flat_colour, lines_through_text, hair_strands, saturated_cuts, live_texture, moving_fabric, small_letters,
    big_logo, translucent, moving_background, fast_camera, hard_cut, gradual_fade, several_areas, overlapping,
    protected)}
