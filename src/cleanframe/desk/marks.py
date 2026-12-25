"""The masks as they will be used, as one picture for drawing. No Qt.

Made with the same function as reconstruction and export (``masks.refined``), so what is shown is what happens.
"""

from __future__ import annotations

from collections.abc import Collection

import cv2
import numpy as np

from ..masks import MaskDocument, StaticMask, refined

Box = tuple[int, int, int, int]  # x, y, width, height
PAINT, CORE, ALPHA, FLAG = range(4)
OTHER, PROTECTED = 128, 255  # Values of ``FLAG``.


def union(a: Box | None, b: Box | None) -> Box | None:
    if not a or not b or not a[2] or not b[2]:
        return a if a and a[2] else b
    x, y = min(a[0], b[0]), min(a[1], b[1])
    return x, y, max(a[0] + a[2], b[0] + b[2]) - x, max(a[1] + a[3], b[1] + b[3]) - y


def grown(box: Box, by: int, width: int, height: int) -> Box:
    x, y = max(0, box[0] - by), max(0, box[1] - by)
    return x, y, min(width, box[0] + box[2] + by) - x, min(height, box[1] + box[3] + by) - y


class Marks:
    """``data`` holds for every pixel: whether it is painted, whether it is replaced fully, how strongly it is
    replaced, and whether it is protected or belongs to another area."""

    def __init__(self) -> None:
        self.data: np.ndarray | None = None
        self.stamp = 0
        self._boxes: dict[int, Box] = {}  # The painted part of each version of an area.
        self._drawn: Box | None = None
        self._own: Box | None = None  # The part of it that belongs to the selected area.
        self._others: tuple = ()

    def _box(self, layer: StaticMask) -> Box:
        if layer.stamp not in self._boxes:
            if len(self._boxes) > 200:
                self._boxes.clear()
            box = cv2.boundingRect(layer.bitmap)
            self._boxes[layer.stamp] = box if layer.protect is None else union(box, cv2.boundingRect(layer.protect))
        return self._boxes[layer.stamp]

    def update(self, doc: MaskDocument, area: Box | None = None, hidden: Collection[str] = ()) -> Box:
        """Draw again, everything or what a change of the paint in ``area`` can affect. Returns the part that may have
        changed. Areas in ``hidden`` are left out."""
        w, h = doc.width, doc.height
        fresh = self.data is None or self.data.shape[:2] != (h, w)
        if fresh:
            self.data, self._drawn, area = np.zeros((h, w, 4), np.uint8), None, None
        settings = doc.settings_of(doc.layer)
        reach = abs(settings.expand) + max(0, settings.feather) + 2
        layers = [x for x in doc.layers if x.enabled and x.visible and x.id not in hidden]
        if area is None:
            now = None
            for x in layers:
                box = self._box(x)
                if box[2]:
                    now = union(now, grown(box, reach, w, h) if x is doc.layer else box)
            others = (doc.layer.id, *((x.id, x.stamp) for x in layers if x is not doc.layer))
            own = grown(self._box(doc.layer), reach, w, h) if doc.layer in layers and self._box(doc.layer)[2] else None
            if others == self._others and not fresh:  # Only the selected area, however far apart they are.
                box = union(own, self._own)
            else:
                box = union(now, self._drawn)
            self._drawn, self._own, self._others = now, own, others
        else:
            if area[2] <= 0 or area[3] <= 0:  # A stroke beside the picture.
                return 0, 0, 0, 0
            box = grown(area, reach, w, h)
            self._drawn, self._own = union(self._drawn, box), union(self._own, box)
        self.stamp += 1
        if not box or not box[2] or not box[3]:
            return (0, 0, w, h) if fresh else (0, 0, 0, 0)
        x, y, bw, bh = box
        out = np.zeros((bh, bw, 4), np.uint8)
        part = np.s_[y : y + bh, x : x + bw]
        for layer in layers:
            if layer is not doc.layer:
                out[..., FLAG][layer.bitmap[part] > 127] = OTHER
        if doc.layer in layers:
            # Pixels at the edge of the box depend on paint a little further out.
            wide = grown(box, reach, w, h)
            around = np.s_[wide[1] : wide[1] + wide[3], wide[0] : wide[0] + wide[2]]
            here = np.s_[y - wide[1] : y - wide[1] + bh, x - wide[0] : x - wide[0] + bw]
            paint = doc.layer.bitmap[around] > 127
            kept = None if doc.layer.protect is None else doc.layer.protect[around] > 127
            made = refined(paint, settings.refine, kept)
            out[..., PAINT] = paint[here] * np.uint8(255)
            out[..., CORE] = made.core[here] * np.uint8(255)
            # Rounded up, so that a pixel that changes a little never looks untouched.
            out[..., ALPHA] = np.ceil(made.alpha[here] * 255)
            if kept is not None:
                out[..., FLAG][kept[here]] = PROTECTED
        self.data[part] = out
        return (0, 0, w, h) if fresh else box

    def counts(self, doc: MaskDocument) -> dict[str, int]:
        """Pixels of the selected area: painted, added by expansion, added by the soft edge, and protected."""
        layer, settings = doc.layer, doc.settings_of(doc.layer)
        box = self._box(layer)
        none = {"paint": 0, "expansion": 0, "feather": 0, "protected": 0, "kept": 0}
        if not box[2]:
            return none
        x, y, w, h = grown(box, abs(settings.expand) + max(0, settings.feather) + 2, doc.width, doc.height)
        part = np.s_[y : y + h, x : x + w]
        paint = layer.bitmap[part] > 127
        kept = None if layer.protect is None else layer.protect[part] > 127
        made = refined(paint, settings.refine, kept)
        count = np.count_nonzero
        return {"paint": int(count(paint)), "expansion": int(count(made.core & ~paint)),
                "feather": int(count(made.hole & ~made.core)), "protected": 0 if kept is None else int(count(kept)),
                "kept": 0 if kept is None else int(count(kept & paint))}
