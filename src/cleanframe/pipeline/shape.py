"""What one area removes, independent of when: its crops, the pixels to invent in each, and how they are blended."""

from __future__ import annotations

import hashlib
from collections import OrderedDict
from dataclasses import dataclass

import numpy as np

from ..masks import AreaSettings, refined
from .plan import Rect, crop_rects


@dataclass(frozen=True, eq=False)
class Region:
    """One crop of one area."""

    rect: Rect
    hole: np.ndarray  # Pixels to reconstruct, over the whole crop.
    tight: Rect  # The part of the crop that holds them, on whole chroma samples. In video coordinates.
    used: np.ndarray  # The same pixels over ``tight``. These are what is stored.
    alpha: np.ndarray  # How strongly each is blended in, over ``tight``. Zero wherever ``used`` is false.
    digest: str  # Identifies crop and pixels.
    keep: np.ndarray | None = None  # Protected pixels over ``tight``, if there are any.

    def extract(self, crop: np.ndarray) -> np.ndarray:
        x, y = self.tight.x - self.rect.x, self.tight.y - self.rect.y
        return crop[y : y + self.tight.h, x : x + self.tight.w][self.used]


@dataclass(frozen=True, eq=False)
class Shape:
    box: Rect
    hole: np.ndarray  # Over ``box``.
    regions: tuple[Region, ...]

    def clip(self, rect: Rect) -> np.ndarray | None:
        """This area's pixels inside a crop, or None if it does not reach it."""
        if not self.box.overlaps(rect):
            return None
        out = _window(self.hole, self.box, rect)
        return out if out.any() else None


def _window(mask: np.ndarray, box: Rect, rect: Rect) -> np.ndarray:
    """``mask`` lies at ``box``; return it as seen through ``rect``."""
    out = np.zeros((rect.h, rect.w), mask.dtype)
    x0, y0 = max(box.x, rect.x), max(box.y, rect.y)
    x1, y1 = min(box.x + box.w, rect.x + rect.w), min(box.y + box.h, rect.y + rect.h)
    if x0 < x1 and y0 < y1:
        out[y0 - rect.y : y1 - rect.y, x0 - rect.x : x1 - rect.x] = mask[y0 - box.y : y1 - box.y,
                                                                         x0 - box.x : x1 - box.x]
    return out


def bits_digest(mask: np.ndarray, *more: object) -> str:
    head = repr((mask.shape, *more)).encode()
    return hashlib.sha256(head + np.packbits(mask).tobytes()).hexdigest()[:16]


def make_shape(bitmap: np.ndarray, settings: AreaSettings, engine_context: float,
               protect: np.ndarray | None = None) -> Shape | None:
    """None when nothing is left to remove, for instance after shrinking a thin stroke away.

    Protected pixels are not part of the hole, so an engine sees them as good picture and continues from them. Nothing
    is stored or blended there. When an engine works at a reduced size, its smaller hole may cover them, which does no
    harm: only the pixels of the full-size hole are taken from its answer.
    """
    height, width = bitmap.shape
    painted = bitmap > 127
    rows, columns = np.flatnonzero(painted.any(1)), np.flatnonzero(painted.any(0))
    if not len(rows):
        return None
    # Work on the painted part only: at 4K that is many times faster than the whole picture.
    pad = abs(settings.expand) + settings.feather + 4
    x0, y0 = max(0, int(columns[0]) - pad), max(0, int(rows[0]) - pad)
    x1, y1 = min(width, int(columns[-1]) + 1 + pad), min(height, int(rows[-1]) + 1 + pad)
    box, part = Rect(x0, y0, x1 - x0, y1 - y0), painted[y0:y1, x0:x1]
    kept = protect[y0:y1, x0:x1] > 127 if protect is not None and protect[y0:y1, x0:x1].any() else None
    made = refined(part, settings.refine, kept)
    hole, alpha = made.hole, made.alpha
    if not hole.any():
        return None
    rects = crop_rects(hole, settings.context * engine_context, at=(x0, y0), size=(height, width))
    regions = []
    for rect in sorted(rects, key=lambda r: (r.y, r.x)):
        here = _window(hole, box, rect)
        ys, xs = np.nonzero(here)
        # Even offsets, and even sizes unless the picture itself ends there.
        a, b = int(xs.min()) // 2 * 2, int(ys.min()) // 2 * 2
        c, d = min(rect.w, (int(xs.max()) + 2) // 2 * 2), min(rect.h, (int(ys.max()) + 2) // 2 * 2)
        tight = Rect(rect.x + a, rect.y + b, c - a, d - b)
        regions.append(Region(rect, here, tight, here[b:d, a:c].copy(), _window(alpha, box, tight),
                              bits_digest(here, rect.x, rect.y),
                              None if kept is None else _window(kept, box, tight)))
    return Shape(box, hole, tuple(regions))


class ShapeCache:
    """Working out a shape takes tens of milliseconds at 4K, so recent ones are kept."""

    def __init__(self, limit: int = 40) -> None:
        self.limit = limit
        self._shapes: OrderedDict[tuple, Shape | None] = OrderedDict()
        self._paint: dict[int, str] = {}

    def paint(self, layer) -> str:
        if layer.stamp not in self._paint:
            kept = layer.protected()
            self._paint[layer.stamp] = bits_digest(layer.bitmap > 127, *([] if kept is None else [bits_digest(kept)]))
            if len(self._paint) > self.limit:
                del self._paint[next(iter(self._paint))]
        return self._paint[layer.stamp]

    def get(self, layer, settings: AreaSettings, engine_context: float) -> Shape | None:
        key = layer.stamp, settings.expand, settings.feather, settings.context * engine_context
        if key not in self._shapes:
            self._shapes[key] = make_shape(layer.bitmap, settings, engine_context, layer.protect)
            if len(self._shapes) > self.limit:
                self._shapes.popitem(last=False)
        self._shapes.move_to_end(key)
        return self._shapes[key]
