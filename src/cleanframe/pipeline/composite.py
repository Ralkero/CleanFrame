"""Putting reconstructed pixels back into the original frame."""

from __future__ import annotations

import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import av
import numpy as np

from ..errors import CleanFrameError
from ..media.color import YuvCodec, planes, to_planar
from .plan import Rect
from .resolve import Piece
from .shape import Region
from .store import Damaged

#: Blending 4K on one thread takes longer than decoding it.
_threads = ThreadPoolExecutor(min(6, max(1, (os.cpu_count() or 2) // 2)), "blend")
STRIP = 32  # The fewest rows worth a thread of their own.


@dataclass
class Composite:
    frame: av.VideoFrame
    changed: list[Rect] = field(default_factory=list)
    done: list[str] = field(default_factory=list)  # Ids of the areas repaired on this frame.
    pending: list[str] = field(default_factory=list)  # Ids of the areas that should be, but have no result yet.
    originals: list[tuple[Rect, list[np.ndarray]]] = field(default_factory=list)  # What the changed parts were before.


class Compositor:
    """Combines the results of any number of areas with the original. Used by the viewer and the exporter alike, so
    what is previewed is what is exported.

    ``strict`` is for exporting: a result that is missing or damaged is an error, never the original picture. The
    viewer instead shows what there is, and tells ``on_damage``.
    """

    def __init__(self, pieces: list[Piece], *, strict: bool = False,
                 on_damage: Callable[[Path], None] | None = None) -> None:
        self.pieces = [p for p in pieces if p.area.enabled and (strict or p.area.visible)]
        self.strict, self.on_damage = strict, on_damage

    def first_gap(self, start: int = 0, stop: int | None = None) -> int | None:
        """The first frame that lacks a result, for checking before an export."""
        gaps = []
        for p in self.pieces:
            a, b = max(start, p.area.start), min(p.area.stop if stop is None else stop, p.area.stop)
            if a < b and not p.ready[a:b].all():
                gaps.append(a + int(np.argmin(p.ready[a:b])))
        return min(gaps, default=None)

    def state(self, i: int) -> tuple[bool, bool]:
        """Whether anything is repaired on this frame, and whether everything is."""
        here = [p.ready[i] or p.has_draft(i) for p in self.pieces if p.active(i)]
        return any(here), all(here)

    def covers(self, i: int, earlier: Compositor) -> bool:
        """Whether everything that ``earlier`` blended into frame ``i`` may still be blended in now. If not, a picture
        that was prepared with it shows a result that has been withdrawn since, for instance because the rules for
        unreadable frames changed, and must not be shown as the cleaned frame any more."""
        mine = {(p.area.id, p.recipe, p.region.rect) for p in self.pieces
                if p.active(i) and (p.ready[i] or p.has_draft(i))}
        return all((p.area.id, p.recipe, p.region.rect) in mine for p in earlier.pieces
                   if p.active(i) and (p.ready[i] or p.has_draft(i)))

    def apply(self, frame: av.VideoFrame, i: int, *, keep_originals: bool = False) -> Composite:
        """Blend the results in. Samples outside the blended pixels are bit-identical to the original.

        ``keep_originals`` is for comparing: it adds copies of the samples in and around every changed part."""
        work, missing, areas = [], set(), []
        for piece in self.pieces:
            if not piece.active(i):
                continue
            if piece.area.id not in areas:
                areas.append(piece.area.id)
            try:
                pixels = piece.pixels(i)
            except Damaged as exc:
                pixels = None
                if self.on_damage:
                    self.on_damage(exc.args[0])
            if pixels is None:
                if self.strict:
                    raise CleanFrameError(f"A finished result for “{piece.area.name}” is missing or damaged, so the "
                                          "export was stopped.", "Export again: CleanFrame makes the missing part "
                                          "again and keeps the rest.")
                missing.add(piece.area.id)
            else:
                work.append((piece.region, pixels))
        out = Composite(to_planar(frame), pending=[a for a in areas if a in missing],
                        done=[a for a in areas if a not in missing])
        if not work:
            return out
        frame = out.frame
        frame.make_writable()  # The decoder still uses this picture to predict later ones.
        codec, yuv = YuvCodec.for_frame(frame), planes(frame)
        if keep_originals:
            out.originals = [_around(yuv, region.tight, codec) for region, _ in work]
        for region, pixels in work:
            _put(codec, yuv, region, pixels)
            out.changed.append(region.tight)
        return out


def _put(codec: YuvCodec, yuv: list[np.ndarray], region: Region, pixels: np.ndarray) -> None:
    """Blend one result in, strip by strip on several threads. Gives the same samples as doing it in one go."""
    t = region.tight
    n = min(_threads._max_workers, t.h // STRIP) if t.w % 2 == 0 and t.h % 2 == 0 else 1
    rows = [t.h * k // max(1, n) // 2 * 2 for k in range(n)] + [t.h] if n > 1 else [0, t.h]
    strips = list(zip(rows, rows[1:], strict=False))
    counts = np.cumsum([0, *(np.count_nonzero(region.used[a:b]) for a, b in strips)])

    def original(k: int) -> np.ndarray:
        a, b = strips[k]
        # Colours are smoothed between rows, so a strip needs its neighbours'.
        above, below = min(a, 4), min(t.h - b, 4)
        rgb = codec.crop_rgb(yuv, t.x, t.y + a - above, t.w, b - a + above + below)[above : above + b - a]
        rgb[region.used[a:b]] = pixels[counts[k] : counts[k + 1]].astype(np.float32) / 255
        return rgb

    def blend(k: int, rgb: np.ndarray) -> None:
        a, b = strips[k]
        codec.blend(yuv, t.x, t.y + a, rgb, region.alpha[a:b], None if region.keep is None else region.keep[a:b])

    if n <= 1:
        return blend(0, original(0))
    # All strips are read before the first is written.
    list(_threads.map(blend, range(n), list(_threads.map(original, range(n)))))


def _around(yuv: list[np.ndarray], t: Rect, codec: YuvCodec, margin: int = 4) -> tuple[Rect, list[np.ndarray]]:
    """Copies of the samples of a rectangle and a few pixels more, so that smoothing between them cannot reach out."""
    h, w = yuv[0].shape
    x, y = max(0, t.x - margin) // 2 * 2, max(0, t.y - margin) // 2 * 2
    right, bottom = min(w, (t.x + t.w + margin + 1) // 2 * 2), min(h, (t.y + t.h + margin + 1) // 2 * 2)
    sx, sy = codec.sub_x, codec.sub_y
    colour = np.s_[y // sy : (bottom + sy - 1) // sy, x // sx : (right + sx - 1) // sx]
    return Rect(x, y, right - x, bottom - y), [np.ascontiguousarray(p[part]).copy() for p, part in
                                               zip(yuv, (np.s_[y:bottom, x:right], colour, colour), strict=True)]
