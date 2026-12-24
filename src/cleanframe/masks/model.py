"""What the user wants removed, where and when.

Masks are stored in the video's own pixel grid (before rotation or pixel-aspect correction). A layer answers
one question, ``mask_at(frame)``; static masks return the same bitmap every time. Keyframed, tracked and
detected-text masks are meant to be added as further ``MaskLayer`` kinds without touching the pipeline.
"""

from __future__ import annotations

import hashlib
import uuid
import zlib
from dataclasses import dataclass, field, replace

import cv2
import numpy as np


@dataclass
class MaskLayer:
    """Base for one removal area. Active on frames ``start <= i < stop``."""

    name: str = "Area 1"
    start: int = 0
    stop: int = 0
    enabled: bool = True
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    kind = "abstract"

    def mask_at(self, i: int) -> np.ndarray | None:
        """Boolean bitmap for this frame, or None when the layer is not active."""
        raise NotImplementedError

    def is_empty(self) -> bool:
        raise NotImplementedError

    def fingerprint(self) -> str:
        raise NotImplementedError

    def active(self, i: int) -> bool:
        return self.enabled and self.start <= i < self.stop


@dataclass
class StaticMask(MaskLayer):
    """The same painted bitmap for the whole range."""

    bitmap: np.ndarray = None  # uint8, 0 or 255
    kind = "static"

    def mask_at(self, i: int) -> np.ndarray | None:
        return self.bitmap > 127 if self.active(i) else None

    def is_empty(self) -> bool:
        return self.bitmap is None or not self.bitmap.any()

    def fingerprint(self) -> str:
        return hashlib.sha256(np.packbits(self.bitmap > 127).tobytes()).hexdigest()[:16]


@dataclass(frozen=True)
class _Snapshot:
    layers: tuple[MaskLayer, ...]
    bitmaps: tuple[bytes, ...]
    current: int


class MaskDocument:
    """All removal areas of a project, with undo."""

    LIMIT = 100

    def __init__(self, width: int, height: int, n_frames: int) -> None:
        self.width, self.height, self.n_frames = width, height, n_frames
        self.layers: list[StaticMask] = []
        self.current = 0
        self._undo: list[_Snapshot] = []
        self._redo: list[_Snapshot] = []
        self.add_layer(record=False)

    # -- layers
    @property
    def layer(self) -> StaticMask:
        return self.layers[self.current]

    def add_layer(self, *, record: bool = True) -> StaticMask:
        if record:
            self.checkpoint()
        used = {layer.name for layer in self.layers}
        n = next(k for k in range(1, len(self.layers) + 2) if f"Area {k}" not in used)
        layer = StaticMask(name=f"Area {n}", start=0, stop=self.n_frames,
                           bitmap=np.zeros((self.height, self.width), np.uint8))
        self.layers.append(layer)
        self.current = len(self.layers) - 1
        return layer

    def duplicate_layer(self) -> StaticMask:
        self.checkpoint()
        src = self.layer
        copy = replace(src, name=f"{src.name} copy", id=uuid.uuid4().hex[:12], bitmap=src.bitmap.copy())
        self.layers.insert(self.current + 1, copy)
        self.current += 1
        return copy

    def remove_layer(self, i: int) -> None:
        self.checkpoint()
        del self.layers[i]
        if not self.layers:
            self.add_layer(record=False)
        self.current = min(self.current, len(self.layers) - 1)

    def set_range(self, start: int, stop: int) -> None:
        start = min(max(0, start), self.n_frames - 1)
        stop = min(max(start + 1, stop), self.n_frames)
        self.layer.start, self.layer.stop = start, stop

    def used_layers(self) -> list[StaticMask]:
        return [x for x in self.layers if x.enabled and not x.is_empty()]

    # -- painting; coordinates are video pixels and may be fractional
    def stroke(self, points: list[tuple[float, float]], diameter: float, erase: bool = False) -> tuple:
        """Paint along points. Returns the changed rectangle ``x, y, w, h``."""
        value = 0 if erase else 255
        shift = 4  # Sub-pixel precision for smooth strokes.
        pts = np.rint(np.asarray(points, np.float64) * (1 << shift)).astype(np.int32)
        radius = max(0.5, diameter / 2)
        bitmap = self.layer.bitmap
        for p in pts:
            cv2.circle(bitmap, tuple(int(v) for v in p), int(radius * (1 << shift)), value, -1, cv2.LINE_8, shift)
        if len(pts) > 1:
            cv2.polylines(bitmap, [pts.reshape(-1, 1, 2)], False, value, max(1, round(diameter)), cv2.LINE_8, shift)
        pad = radius + 2
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        return self._clip(min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad)

    def polygon(self, points: list[tuple[float, float]], erase: bool = False) -> tuple:
        pts = np.rint(np.asarray(points, np.float64) * 16).astype(np.int32).reshape(-1, 1, 2)
        cv2.fillPoly(self.layer.bitmap, [pts], 0 if erase else 255, cv2.LINE_8, 4)
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        return self._clip(min(xs) - 1, min(ys) - 1, max(xs) + 1, max(ys) + 1)

    def replace_bitmap(self, bitmap: np.ndarray) -> None:
        """Use a whole new bitmap for the current layer, scaled to the video if needed. Anything over 50% counts."""
        self.checkpoint()
        size = (self.width, self.height)
        if bitmap.shape != size[::-1]:
            bitmap = cv2.resize(bitmap, size, interpolation=cv2.INTER_LINEAR)
        self.layer.bitmap = np.where(bitmap > 127, 255, 0).astype(np.uint8)

    def rectangle(self, x0: float, y0: float, x1: float, y1: float, erase: bool = False) -> tuple:
        x, y, w, h = self._clip(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        self.layer.bitmap[y : y + h, x : x + w] = 0 if erase else 255
        return x, y, w, h

    def clear(self) -> None:
        self.checkpoint()
        self.layer.bitmap[:] = 0

    def _clip(self, x0: float, y0: float, x1: float, y1: float) -> tuple[int, int, int, int]:
        a, b = max(0, int(np.floor(x0))), max(0, int(np.floor(y0)))
        c, d = min(self.width, int(np.ceil(x1))), min(self.height, int(np.ceil(y1)))
        return a, b, max(0, c - a), max(0, d - b)

    # -- undo
    def _snapshot(self) -> _Snapshot:
        layers = tuple(replace(x, bitmap=None) for x in self.layers)
        packed = tuple(zlib.compress(np.packbits(x.bitmap > 127).tobytes(), 1) for x in self.layers)
        return _Snapshot(layers, packed, self.current)

    def _restore(self, snap: _Snapshot) -> None:
        self.layers = []
        for layer, data in zip(snap.layers, snap.bitmaps, strict=True):
            bits = np.unpackbits(np.frombuffer(zlib.decompress(data), np.uint8), count=self.width * self.height)
            self.layers.append(replace(layer, bitmap=bits.reshape(self.height, self.width) * np.uint8(255)))
        self.current = snap.current

    def checkpoint(self) -> None:
        """Call before a change so it can be undone."""
        self._undo.append(self._snapshot())
        del self._undo[: -self.LIMIT]
        self._redo.clear()

    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> bool:
        if not self._undo:
            return False
        self._redo.append(self._snapshot())
        self._restore(self._undo.pop())
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        self._undo.append(self._snapshot())
        self._restore(self._redo.pop())
        return True
