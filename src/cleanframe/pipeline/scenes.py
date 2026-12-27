"""Finding hard cuts, so reconstruction never borrows pixels from a different shot.

How different two pictures are is a number from 0 to 255. On disk, ``-1`` stands for a frame that was not looked at yet,
so a real number must never be negative: see ``difference`` and ``Scenes.record``.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Iterator
from pathlib import Path

import cv2
import numpy as np

from .store import replace_file

log = logging.getLogger(__name__)
THUMB = (64, 36)
FILE = "scenes-2.npy"
"""Until 0.4.0-preview.2 the file was ``scenes.npy``. Its numbers were too low wherever strong colours changed, because
the sum did not fit into 16 bits, and nothing in the file says for which frames. So it is not read any more. It is
left where it is: older versions still use it."""
UNKNOWN = -1.0


def thumbnail(rgb: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(cv2.resize(rgb, THUMB, interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2HSV).astype(np.int16)


def difference(a: np.ndarray, b: np.ndarray) -> float:
    """Mean change between two thumbnails, 0 to 255. Hue is weighted by saturation because grey has no hue."""
    # In 32 bits: the largest product below is 90 * 2 * 255 = 45,900, which 16 bits cannot hold.
    a, b = a.astype(np.int32), b.astype(np.int32)
    hue = np.abs(a[..., 0] - b[..., 0])
    hue = np.minimum(hue, 180 - hue) * 2 * np.minimum(a[..., 1], b[..., 1]) / 255
    return float((hue.mean() + np.abs(a[..., 1] - b[..., 1]).mean() + np.abs(a[..., 2] - b[..., 2]).mean()) / 3)


def valid(scores: np.ndarray) -> bool:
    """Every number is one that ``difference`` can give."""
    return bool(np.isfinite(scores).all() and (scores >= 0).all() and (scores <= 255).all())


def walk(reader, start: int, stop: int) -> Iterator[tuple[int, float]]:
    """How different each frame of ``start..stop`` is from the one before it, one after the other."""
    previous = None
    for i, frame in reader.frames(max(0, start - 1), stop):
        small = frame.reformat(width=THUMB[0], height=THUMB[1], format="rgb24", interpolation="AREA").to_ndarray()
        thumb = cv2.cvtColor(small, cv2.COLOR_RGB2HSV).astype(np.int16)
        if i >= start:
            yield i, 0.0 if previous is None else difference(previous, thumb)
        previous = thumb


REACH = 3  # Neighbours a cut is compared with, on each side.


def find_cuts(differences: np.ndarray, threshold: float = 14.0, ratio: float = 3.0) -> list[int]:
    """Frames that begin a new shot. ``differences[i]`` compares frame i with frame i-1.

    A cut has to stand out from its neighbours, not just be large, so fast pans and shake do not count. Fades
    change gradually and are left whole on purpose: splitting inside one would show a seam.
    """
    cuts = []
    n = len(differences)
    for i in np.flatnonzero(differences >= threshold):
        i = int(i)
        if i == 0:
            continue
        around = [differences[j] for j in range(max(1, i - REACH), min(n, i + REACH + 1)) if j != i]
        # A flash is two large jumps with the same picture on both sides; the local maximum rule keeps it to one.
        if differences[i] >= ratio * (np.median(around) if around else 0) and differences[i] >= max(around, default=0):
            cuts.append(i)
    return cuts


class Scenes:
    """Where one video's shots begin. Examined piece by piece as previews need it, and remembered on disk."""

    def __init__(self, folder: Path, total: int) -> None:
        self.path, self.total = folder / FILE, total
        self.scores = self._load()

    def _load(self) -> np.ndarray:
        """Difference of each frame from the one before; negative where not examined yet."""
        try:
            scores = np.load(self.path, allow_pickle=False)
            if scores.shape == (self.total,) and scores.dtype == np.float32:
                if valid(scores[scores != UNKNOWN]):
                    return scores
                log.warning("%s holds numbers that no comparison can give, so the video is examined again", self.path)
        except (OSError, ValueError, EOFError):
            pass
        scores = np.full(self.total, UNKNOWN, np.float32)
        scores[0] = 0
        return scores

    def unknown(self, start: int, stop: int) -> list[tuple[int, int]]:
        """Stretches of ``start..stop`` (widened to what the cut rule looks at) that still have to be examined."""
        start, stop = max(0, start - REACH), min(self.total, stop + REACH)
        gaps = np.flatnonzero(np.diff(np.concatenate([[0], self.scores[start:stop] < 0, [0]])))
        return [(start + int(a), start + int(b)) for a, b in gaps.reshape(-1, 2)]

    def record(self, start: int, scores: np.ndarray) -> None:
        if not valid(np.asarray(scores)):
            # Not cut off at zero: a number like that means the arithmetic is wrong, and it would hide a scene cut.
            raise ValueError("A difference between two pictures is negative, not a number, or above 255")
        other = self._load()  # Another window may have examined a different part meanwhile.
        self.scores = np.where(self.scores < 0, other, self.scores)
        self.scores[start : start + len(scores)] = scores
        self.path.parent.mkdir(parents=True, exist_ok=True)
        partial = self.path.with_name(f"scenes.{os.getpid()}.part")
        with partial.open("wb") as f:
            np.save(f, self.scores)
        replace_file(partial, self.path)  # The window and the engine both read and write it.

    def cuts(self) -> list[int]:
        """Every cut found so far."""
        found = find_cuts(self.scores)
        return [c for c in found if not self.unknown(c, c + 1)]
