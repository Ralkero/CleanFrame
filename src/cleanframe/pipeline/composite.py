"""Putting reconstructed pixels back into the original frame."""

from __future__ import annotations

import av
import numpy as np

from ..media.color import YuvCodec, planes, to_planar
from .plan import MaskTimeline, Rect
from .store import ResultStore


class Compositor:
    """Used by both the viewer and the exporter, so what is previewed is what is exported."""

    def __init__(self, timeline: MaskTimeline, store: ResultStore) -> None:
        self.timeline = timeline
        self.store = store
        self.rects = store.rects()
        self._areas: dict[tuple, tuple[Rect, np.ndarray, np.ndarray] | None] = {}

    def area(self, region: int, i: int) -> tuple[Rect, np.ndarray, np.ndarray] | None:
        """The part of a region that changes: its rectangle, blend alpha, and which pixels are stored."""
        key = region, self.timeline.key(i)
        if key not in self._areas:
            rect = self.rects[region]
            alpha = self.timeline.alpha(i, rect)
            ys, xs = np.nonzero(alpha)
            if len(ys):
                # Whole chroma samples: even offsets, and even sizes unless the picture itself ends there.
                x0, y0 = xs.min() // 2 * 2, ys.min() // 2 * 2
                x1, y1 = min(rect.w, (xs.max() + 2) // 2 * 2), min(rect.h, (ys.max() + 2) // 2 * 2)
                alpha = alpha[y0:y1, x0:x1].copy()
                tight = Rect(rect.x + int(x0), rect.y + int(y0), int(x1 - x0), int(y1 - y0))
                self._areas[key] = tight, alpha, alpha > 0
            else:
                self._areas[key] = None
        return self._areas[key]

    def extract(self, region: int, i: int, crop: np.ndarray) -> np.ndarray:
        """The pixels to store, from a reconstructed crop covering the region."""
        area = self.area(region, i)
        if area is None:
            return np.empty((0, 3), np.uint8)
        tight, _, used = area
        rect = self.rects[region]
        x, y = tight.x - rect.x, tight.y - rect.y
        return crop[y : y + tight.h, x : x + tight.w][used]

    def ready(self, i: int) -> bool:
        """True when every region that needs work on this frame has a result."""
        return all(self.area(r, i) is None or self.store.has(r, i) for r in range(len(self.rects)))

    def touched(self, i: int) -> list[Rect]:
        return [area[0] for r in range(len(self.rects)) if (area := self.area(r, i))]

    def has_result(self, i: int) -> bool:
        """True when this frame differs from the original and everything for it is ready."""
        return bool(self.touched(i)) and self.ready(i)

    def apply(self, frame: av.VideoFrame, i: int) -> av.VideoFrame:
        """Return the frame with results blended in. Samples outside the blend area are bit-identical."""
        work = []
        for region in range(len(self.rects)):
            area = self.area(region, i)
            pixels = self.store.read(region, i) if area else None
            if pixels is not None:
                work.append((area, pixels))
        frame = to_planar(frame)
        if not work:
            return frame
        frame.make_writable()  # The decoder still uses this picture to predict later ones.
        codec, yuv = YuvCodec.for_frame(frame), planes(frame)
        for (tight, alpha, used), pixels in work:
            rgb = codec.crop_rgb(yuv, tight.x, tight.y, tight.w, tight.h)
            rgb[used] = pixels.astype(np.float32) / 255
            codec.blend(yuv, tight.x, tight.y, rgb, alpha)
        return frame
