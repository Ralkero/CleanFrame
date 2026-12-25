"""Putting reconstructed pixels back into the original frame."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import av
import numpy as np

from ..errors import CleanFrameError
from ..media.color import YuvCodec, planes, to_planar
from .plan import Rect
from .resolve import Piece
from .store import Damaged


@dataclass
class Composite:
    frame: av.VideoFrame
    changed: list[Rect] = field(default_factory=list)
    done: list[str] = field(default_factory=list)  # Ids of the areas repaired on this frame.
    pending: list[str] = field(default_factory=list)  # Ids of the areas that should be, but have no result yet.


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

    def first_gap(self) -> int | None:
        """The first frame that lacks a result, for checking before an export."""
        gaps = [p.area.start + int(np.argmin(p.ready[p.area.start : p.area.stop])) for p in self.pieces
                if not p.ready[p.area.start : p.area.stop].all()]
        return min(gaps, default=None)

    def state(self, i: int) -> tuple[bool, bool]:
        """Whether anything is repaired on this frame, and whether everything is."""
        here = [p.ready[i] or p.has_draft(i) for p in self.pieces if p.active(i)]
        return any(here), all(here)

    def apply(self, frame: av.VideoFrame, i: int) -> Composite:
        """Blend the results in. Samples outside the blended pixels are bit-identical to the original."""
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
        for region, pixels in work:
            t = region.tight
            rgb = codec.crop_rgb(yuv, t.x, t.y, t.w, t.h)
            rgb[region.used] = pixels.astype(np.float32) / 255
            codec.blend(yuv, t.x, t.y, rgb, region.alpha, region.keep)
            out.changed.append(t)
        return out
