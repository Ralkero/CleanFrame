"""Deciding what to reconstruct: which crops, and which overlapping runs of frames."""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from ..masks import MaskDocument, RefineSettings, blend_alpha, removal_mask


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    w: int
    h: int

    @property
    def slices(self) -> tuple[slice, slice]:
        return slice(self.y, self.y + self.h), slice(self.x, self.x + self.w)

    def overlaps(self, o: Rect) -> bool:
        return self.x < o.x + o.w and o.x < self.x + self.w and self.y < o.y + o.h and o.y < self.y + self.h

    def union(self, o: Rect) -> Rect:
        x, y = min(self.x, o.x), min(self.y, o.y)
        return Rect(x, y, max(self.x + self.w, o.x + o.w) - x, max(self.y + self.h, o.y + o.h) - y)


@dataclass(frozen=True)
class Window:
    """Frames given to the model together. Only ``keep`` frames produce output; the rest are context."""

    start: int
    stop: int


@dataclass
class Segment:
    """One unbroken stretch inside one shot where the crop has something to remove."""

    start: int
    stop: int
    windows: list[Window]


@dataclass
class Region:
    rect: Rect
    segments: list[Segment] = field(default_factory=list)


class MaskTimeline:
    """Refined masks per frame, computed once for each distinct combination of active areas."""

    def __init__(self, document: MaskDocument, refine: RefineSettings) -> None:
        self.layers = document.used_layers()
        self.refine = refine
        self.shape = (document.height, document.width)
        self._cache: dict[tuple, tuple[np.ndarray, np.ndarray]] = {}

    def key(self, i: int) -> tuple:
        return tuple(k for k, layer in enumerate(self.layers) if layer.active(i))

    def _refined(self, key: tuple) -> tuple[np.ndarray, np.ndarray]:
        if key not in self._cache:
            painted = np.zeros(self.shape, bool)
            for k in key:
                painted |= self.layers[k].bitmap > 127
            self._cache[key] = removal_mask(painted, self.refine), blend_alpha(painted, self.refine)
        return self._cache[key]

    def removal(self, i: int, rect: Rect) -> np.ndarray:
        return self._refined(self.key(i))[0][rect.slices]

    def alpha(self, i: int, rect: Rect) -> np.ndarray:
        return self._refined(self.key(i))[1][rect.slices]

    def union(self, start: int, stop: int) -> np.ndarray:
        keys = {self.key(i) for i in self.breakpoints(start, stop)}
        out = np.zeros(self.shape, bool)
        for key in keys:
            out |= self._refined(key)[0]
        return out

    def breakpoints(self, start: int, stop: int) -> list[int]:
        """First frames of every stretch with a constant set of active areas."""
        edges = {start}
        for layer in self.layers:
            edges |= {e for e in (layer.start, layer.stop) if start < e < stop}
        return sorted(edges)


def crop_rects(mask: np.ndarray, context: float = 1.0, align: int = 64, min_size: int = 128) -> list[Rect]:
    """Crops that cover the mask with enough surrounding picture for a model to work from.

    Areas whose crops touch are merged, since processing the same pixels twice would cost more and could seam.
    Sizes are rounded up to ``align`` because a GPU library tunes itself once per size, which can take a minute.
    """
    height, width = mask.shape
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    boxes = [Rect(*(int(v) for v in stats[i][:4])) for i in range(1, count)]
    # Letters are separate components: join close ones first so padding is based on the whole line of text.
    near = max(16, height // 20)
    boxes = _merge(boxes, lambda b: Rect(b.x - near, b.y - near, b.w + 2 * near, b.h + 2 * near))

    def pad(b: Rect) -> Rect:
        margin = int(context * max(48, height // 14, min(b.w, b.h) * 0.6))
        return _fit(b, margin, width, height, align, min_size)

    while True:
        padded = [pad(b) for b in boxes]
        merged = _merge(boxes, pad)
        if len(merged) == len(boxes):
            return padded
        boxes = merged


def _merge(boxes: list[Rect], grow) -> list[Rect]:
    boxes = list(boxes)
    i = 0
    while i < len(boxes):
        for j in range(i + 1, len(boxes)):
            if grow(boxes[i]).overlaps(grow(boxes[j])):
                boxes[i] = boxes[i].union(boxes.pop(j))
                i = -1
                break
        i += 1
    return boxes


def _fit(b: Rect, margin: int, width: int, height: int, align: int, min_size: int) -> Rect:
    def axis(lo: int, size: int, limit: int) -> tuple[int, int]:
        a, z = lo - margin, lo + size + margin
        if z - a < min_size:
            a -= (min_size - (z - a)) // 2
            z = a + min_size
        # Near an edge, take the missing context from the other side.
        if a < 0:
            a, z = 0, min(limit, z - a)
        if z > limit:
            a, z = max(0, a - (z - limit)), limit
        a = a // align * align
        z = min(limit, a + -(-(z - a) // align) * align)
        return a, z - a

    x, w = axis(b.x, b.w, width)
    y, h = axis(b.y, b.h, height)
    return Rect(x, y, w, h)


def split_windows(start: int, stop: int, length: int, overlap: int) -> list[Window]:
    """Cover ``start..stop`` with windows of at most ``length`` frames, neighbours sharing ``overlap`` or more."""
    total = stop - start
    if total <= length:
        return [Window(start, stop)]
    step = length - overlap
    if step < 1:
        raise ValueError("overlap must be smaller than the window")
    # Share the frames evenly: two windows of 56 for 90 frames, not two of 80. Multiples of 8 keep GPU tuning reusable.
    count = -(-(total - overlap) // step)
    even = -(-(total + (count - 1) * overlap) // count)
    length = min(length, -(-even // 8) * 8)
    step = length - overlap
    starts = list(range(start, stop - length, step)) + [stop - length]
    return [Window(s, s + length) for s in starts]


def build_plan(timeline: MaskTimeline, start: int, stop: int, cuts: list[int], *, window: int, overlap: int,
               lead: int, context: float = 1.0, align: int = 64, limit: int | None = None) -> list[Region]:
    """Plan reconstruction of frames ``start..stop``.

    ``lead`` frames are added on both sides of a segment when they belong to the same shot. Text often appears
    only for a while, so those frames can show the real background that the model should restore.
    """
    limit = stop if limit is None else limit
    mask = timeline.union(start, stop)
    if not mask.any():
        return []
    regions = []
    edges = timeline.breakpoints(start, stop) + [stop]
    shots = sorted({0, limit, *(c for c in cuts if 0 < c < limit)})
    for rect in crop_rects(mask, context, align):
        region = Region(rect)
        # Stretches where anything in this crop is masked, then cut at shot boundaries.
        runs: list[list[int]] = []
        for a, b in zip(edges, edges[1:], strict=False):
            if timeline.removal(a, rect).any():
                if runs and runs[-1][1] == a:
                    runs[-1][1] = b
                else:
                    runs.append([a, b])
        for a, b in runs:
            for lo, hi in zip(shots, shots[1:], strict=False):
                s, e = max(a, lo), min(b, hi)
                if s < e:
                    full = split_windows(max(lo, s - lead), min(hi, e + lead), window, overlap)
                    used = [w for w in full if w.stop > s and w.start < e]
                    region.segments.append(Segment(s, e, used))
        if region.segments:
            regions.append(region)
    return regions


def crossfade_weight(window: Window, i: int, previous: Window | None, following: Window | None) -> float:
    """How much this window contributes to frame ``i``. Weights over all windows are normalised by the caller."""
    weight = 1.0
    if previous is not None and i < previous.stop:
        weight = min(weight, (i - window.start + 1) / (previous.stop - window.start + 1))
    if following is not None and i >= following.start:
        weight = min(weight, (window.stop - i) / (window.stop - following.start + 1))
    return weight
