"""Frames for the graphics card: the decoder's own planes, plus the original of what was repaired."""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import count

import numpy as np

from ..desk import playback
from ..media.color import YuvCodec, to_planar
from ..pipeline.composite import Compositor
from ..pipeline.plan import Rect

_serials = count(1)


@dataclass
class Plane:
    data: memoryview
    width: int
    height: int
    stride: int  # Bytes for each row.


@dataclass
class Shown:
    index: int
    planes: list[Plane]  # Repaired where there are results.
    codec: YuvCodec
    keep: object  # Owns the memory of ``planes``.
    originals: list[tuple[Rect, list[np.ndarray]]] = field(default_factory=list)
    done: list[str] = field(default_factory=list)
    pending: list[str] = field(default_factory=list)
    serial: int = field(default_factory=lambda: next(_serials))


class Player(playback.Player):
    BACKLOG = 1
    GUESS = True
    THREADS = 12  # For decoding. More does not find a frame sooner and costs memory: each keeps a whole picture or two.

    def prepare(self, i: int, frame, compositor: Compositor | None, moving: bool) -> Shown:
        planar, extra = to_planar(frame), {}
        if compositor is not None:
            made = compositor.apply(planar, i, keep_originals=True)
            planar = made.frame
            extra = {"originals": made.originals, "done": made.done, "pending": made.pending}
        planes = [Plane(memoryview(p), p.width, p.height, p.line_size) for p in planar.planes[:3]]
        return Shown(i, planes, YuvCodec.for_frame(planar), planar, **extra)
