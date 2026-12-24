"""Finding hard cuts, so reconstruction never borrows pixels from a different shot."""

from __future__ import annotations

import cv2
import numpy as np

THUMB = (64, 36)


def thumbnail(rgb: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(cv2.resize(rgb, THUMB, interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2HSV).astype(np.int16)


def difference(a: np.ndarray, b: np.ndarray) -> float:
    """Mean change between two thumbnails, 0 to 255. Hue is weighted by saturation because grey has no hue."""
    hue = np.abs(a[..., 0] - b[..., 0])
    hue = np.minimum(hue, 180 - hue) * 2 * np.minimum(a[..., 1], b[..., 1]) / 255
    return float((hue.mean() + np.abs(a[..., 1] - b[..., 1]).mean() + np.abs(a[..., 2] - b[..., 2]).mean()) / 3)


def find_cuts(differences: np.ndarray, threshold: float = 14.0, ratio: float = 3.0, reach: int = 3) -> list[int]:
    """Frames that begin a new shot. ``differences[i]`` compares frame i with frame i-1.

    A cut has to stand out from its neighbours, not just be large, so fast pans and shake do not count. Fades
    change gradually and are left whole on purpose: splitting inside one would show a seam.
    """
    cuts = []
    n = len(differences)
    for i in range(1, n):
        d = differences[i]
        if d < threshold:
            continue
        around = [differences[j] for j in range(max(1, i - reach), min(n, i + reach + 1)) if j != i]
        # A flash is two large jumps with the same picture on both sides; the local maximum rule keeps it to one.
        if d >= ratio * (np.median(around) if around else 0) and d >= max(around, default=0):
            cuts.append(i)
    return cuts
