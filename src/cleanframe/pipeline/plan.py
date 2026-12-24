"""Geometry: which crops of the picture, and which overlapping runs of frames."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass

import cv2
import numpy as np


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


@dataclass(frozen=True, order=True)
class Window:
    """Frames given to an engine together."""

    start: int
    stop: int


def crop_rects(mask: np.ndarray, context: float = 1.0, align: int = 64, min_size: int = 128,
               at: tuple[int, int] = (0, 0), size: tuple[int, int] | None = None) -> list[Rect]:
    """Crops that cover the mask with enough surrounding picture for a model to work from.

    Areas whose crops touch are merged, since processing the same pixels twice would cost more and could seam.
    Sizes are rounded up to ``align`` because a GPU library tunes itself once per size, which can take a minute.
    ``mask`` may be only the painted part of a picture of ``size`` (height, width), found ``at`` (x, y).
    """
    height, width = size or mask.shape
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    boxes = [Rect(int(x) + at[0], int(y) + at[1], int(w), int(h)) for x, y, w, h, _ in stats[1:count]]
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


def windows_for(first: int, last: int, length: int, overlap: int, cuts: list[int], total: int) -> list[Window]:
    """The runs of frames whose results decide frames ``first..last``.

    They lie on a fixed grid counted from the start of the video, so the same frame is always reconstructed from the
    same run whichever part is previewed first, and any two previews can share results. A run never crosses a cut:
    it is trimmed there, and grown back within its shot if little would be left. Only cuts within ``reach`` frames
    matter, so the answer does not depend on how much of the video has been examined.
    """
    if not 0 <= 2 * overlap < length:
        raise ValueError("overlap must be less than half the window")
    step, least = length - overlap, min(length, max(8, length // 16 * 8))
    edges = [0, *(c for c in cuts if 0 < c < total), total]
    pieces: list[Window] = []
    for k in range(max(0, (first - 3 * length) // step), (last + 3 * length) // step + 1):
        start, stop = k * step, min(k * step + length, total)
        for n in range(max(0, bisect_right(edges, start) - 1), bisect_left(edges, stop)):
            lo, hi = edges[n], edges[n + 1]
            s, e = max(start, lo), min(stop, hi)
            if overlap and e - s < length and (s == lo or e == hi):  # Trimmed: grow it to a size worth doing.
                size = min(length, hi - lo, max(least, -(-(e - s) // 8) * 8))
                if e == hi and s != lo:
                    s = e - size
                else:
                    e = s + size
            pieces.append(Window(s, e))
    kept, end = [], 0
    for w in sorted(pieces, key=lambda w: (w.start, -w.stop)):
        if w.stop > end:  # Otherwise an earlier one contains it.
            kept.append(w)
            end = w.stop
    return [w for w in kept if w.stop > first and w.start < last]


def reach(length: int) -> int:
    """How far from a frame a cut can be and still change which windows cover it."""
    return 4 * length


def weight(window: Window, overlap: int, i: int) -> float:
    """How much a window counts for frame ``i``: rising over its first frames and falling over its last, so two
    neighbours fade into each other. Callers divide by the sum over all windows that cover the frame."""
    return min(1.0, (i - window.start + 1) / (overlap + 1), (window.stop - i) / (overlap + 1))
