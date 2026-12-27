"""How fast this computer was, so that a new job can say how long it takes before it has got far.

Only what was measured here is used. Every sample is one stretch of steady work: what was done, how large the picture
was, and how long each frame took. Loading a model, first-time tuning and pauses are measured apart or left out. Without
a sample of about the same kind and size there is no estimate at all.
"""

from __future__ import annotations

import logging
import math
import threading
from pathlib import Path
from statistics import median

from .. import paths
from .store import read_json, write_json

log = logging.getLogger(__name__)
FORMAT = 1
KEEP = 24  # Samples of each kind.
NEAR = 3.0  # A sample counts for pictures up to so many times larger or smaller.


class Speeds:
    """``kind`` is for example ``render propainter cuda`` or ``export libx265 high``. ``pixels`` belong to one frame."""

    def __init__(self, file: Path | None = None) -> None:
        self.file = file or paths.speeds_file()
        self._lock, self._read, self._kinds = threading.Lock(), 0, {}

    def _samples(self, kind: str) -> list[dict]:
        try:
            at = self.file.stat().st_mtime_ns
        except OSError:
            at = 0
        if at != self._read:
            data = read_json(self.file) or {}
            kinds = data.get("kinds") if data.get("format") == FORMAT else None
            self._kinds, self._read = kinds if isinstance(kinds, dict) else {}, at
        return [s for s in self._kinds.get(kind, []) if isinstance(s, dict) and s.get("seconds", 0) > 0
                and s.get("pixels", 0) > 0]

    def learn(self, kind: str, pixels: float, seconds: float, **more) -> None:
        """``seconds`` for each frame, or in all for something that happens once."""
        if not (seconds > 0 and math.isfinite(seconds) and pixels > 0):
            return
        with self._lock:
            own = [*self._samples(kind), {"pixels": round(pixels), "seconds": round(seconds, 6), **more}][-KEEP:]
            self._kinds[kind] = own
            try:
                write_json(self.file, {"format": FORMAT, "kinds": self._kinds})
                self._read = self.file.stat().st_mtime_ns
            except OSError:
                log.info("Speeds could not be kept", exc_info=True)

    def _close(self, kind: str, pixels: float) -> list[dict]:
        """The samples whose size is nearest."""
        def far(s: dict) -> float:
            return abs(math.log(s["pixels"] / pixels))

        near = sorted((s for s in self._samples(kind) if far(s) <= math.log(NEAR)), key=far)
        return [s for s in near if far(s) <= far(near[0]) + 0.1][-5:]

    def seconds(self, kind: str, pixels: float = 1.0) -> float | None:
        """For one frame. None if nothing like it was measured."""
        with self._lock:
            near = self._close(kind, pixels) if pixels > 0 else []
        return median(s["seconds"] * pixels / s["pixels"] for s in near) if near else None

    def scale(self, kind: str, crop: float) -> float:
        """The working resolution that a crop of this size had before."""
        with self._lock:
            near = [s for s in self._samples(kind) if s.get("crop") and abs(math.log(s["crop"] / crop)) < 0.1]
        return near[-1].get("scale", 1.0) if near else 1.0
