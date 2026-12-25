"""Frames as pictures for the classic window. Timing is in ``desk/playback.py``."""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np
from PySide6.QtGui import QImage

from ..desk import playback
from ..media import YuvCodec
from ..media.color import planes, to_display_rgb
from ..pipeline.composite import Compositor

PLAYBACK_WIDTH = 1600  # Larger video is shown reduced while it moves, and in full when it stops.


@dataclass
class Shown:
    """One frame ready to draw. ``cleaned`` is None when there is no result for it."""

    index: int
    original: QImage
    cleaned: QImage | None
    done: list[str] = field(default_factory=list)  # Areas repaired on this frame.
    pending: list[str] = field(default_factory=list)  # Areas that still show the original here.


def _image(rgb: np.ndarray, limit: int | None) -> QImage:
    if limit and rgb.shape[1] > limit:
        rgb = cv2.resize(rgb, (limit, round(rgb.shape[0] * limit / rgb.shape[1])), interpolation=cv2.INTER_AREA)
    h, w = rgb.shape[:2]
    return QImage(rgb.data, w, h, w * 3, QImage.Format.Format_RGB888).convertToFormat(QImage.Format.Format_RGB32)


class Player(playback.Player):
    BACKLOG = 2

    def prepare(self, i: int, frame, compositor: Compositor | None, moving: bool) -> Shown:
        limit = PLAYBACK_WIDTH if moving else None
        rgb = to_display_rgb(frame)
        cleaned, done, pending = None, [], []
        if compositor is not None:
            result = compositor.apply(frame, i)
            done, pending = result.done, result.pending
            if result.changed:
                codec, yuv, copy = YuvCodec.for_frame(result.frame), planes(result.frame), rgb.copy()
                for r in result.changed:
                    area = codec.crop_rgb(yuv, r.x, r.y, r.w, r.h)
                    copy[r.slices] = np.rint(area * 255).astype(np.uint8)
                cleaned = _image(copy, limit)
        return Shown(i, _image(rgb, limit), cleaned, done, pending)
