"""Areas from another project, for a video with the same logo or caption in the same place. No Qt."""

from __future__ import annotations

import uuid
from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np

from ..errors import CleanFrameError
from ..masks import AreaSettings, MaskDocument, StaticMask
from ..project import Project

TITLE = "Use areas from another project"


def _fit(bits: np.ndarray, size: tuple[int, int], everything: bool) -> np.ndarray:
    """``bits`` at another size. ``everything``: a pixel counts if any part of it was painted, so no edge of a logo is
    lost by making it smaller. Otherwise more than half of it has to be."""
    if bits.shape == size[::-1]:
        return bits.copy()
    smaller = size[0] < bits.shape[1]
    share = cv2.resize((bits > 127).astype(np.float32), size,
                       interpolation=cv2.INTER_AREA if smaller else cv2.INTER_NEAREST)
    return np.where(share > (1e-4 if everything else 0.5), 255, 0).astype(np.uint8)


def scaled(settings: AreaSettings, by: float) -> AreaSettings:
    """Expansion and soft edge are in pixels, so they follow the size of the picture."""
    def px(n: int) -> int:
        return round(n * by) or (n > 0) - (n < 0)

    return replace(settings, expand=px(settings.expand), feather=px(settings.feather))


def moved(bits: np.ndarray, by: tuple[int, int]) -> np.ndarray:
    """``bits`` further right and down. What leaves the picture is gone."""
    (dx, dy), (h, w), out = by, bits.shape, np.zeros_like(bits)
    if abs(dx) < w and abs(dy) < h:
        out[max(0, dy) : h + min(0, dy), max(0, dx) : w + min(0, dx)] = \
            bits[max(0, -dy) : h - max(0, dy), max(0, -dx) : w - max(0, dx)]
    return out


def _free(name: str, used: set[str]) -> str:
    if name not in used:
        return name
    return next(n for k in range(2, len(used) + 3) if (n := f"{name} ({k})") not in used)


def take_areas(document: MaskDocument, path: str | Path) -> str:
    """Add the painted areas of the project at ``path`` to ``document``, as one step for undo. Returns what to tell.

    The other project and its video are only read, and the video does not have to exist any more. Paint, protection,
    times and settings come along; finished results do not, since they belong to the other video's pictures.
    """
    path = Path(path)
    other = Project.load(path)
    layers = [x for x in other.document.layers if not x.is_empty() or x.shielded()]
    if not layers:
        raise CleanFrameError(f"Nothing is painted in “{path.name}”.", "Choose a project with at least one area.")
    (w, h), size = other.size, (document.width, document.height)
    if abs(w * size[1] - h * size[0]) > 0.01 * w * size[1]:
        raise CleanFrameError("The two videos have different shapes.",
                              f"“{path.name}” was made for {w} × {h}, and this video has {size[0]} × {size[1]}. The "
                              "paint would end up in the wrong place. Nothing has been changed.")

    keep = document.layers
    if len(keep) == 1 and keep[0].is_empty() and not keep[0].shielded() and not keep[0].locked:
        keep = []  # The empty area that every new video starts with.
    used, new, timed = {x.name for x in keep}, [], False
    for x in layers:
        start, stop = x.start, x.stop
        if (start, stop) == (0, other.document.n_frames) or start >= document.n_frames:
            start, stop = 0, document.n_frames  # The whole video stays the whole video, however long it is.
        stop = min(stop, document.n_frames)
        timed = timed or (x.start, x.stop) != (0, other.document.n_frames)
        name = _free(x.name, used)
        used.add(name)
        settings = scaled(other.settings_of(x), size[1] / h)
        new.append(StaticMask(name=name, start=start, stop=stop, enabled=x.enabled, id=uuid.uuid4().hex[:12],
                              settings=None if settings == document.defaults else replace(settings),
                              bitmap=_fit(x.bitmap, size, True),
                              protect=_fit(x.protect, size, False) if x.shielded() else None))
    document.checkpoint()
    document.layers = [*keep, *new]
    document.current = len(keep)

    said = [f"“{new[0].name}” was added" if len(new) == 1 else f"{len(new)} areas were added"]
    said[0] += f" from “{path.stem}”."
    if (w, h) != size:
        said.append(f"The paint was scaled from {w} × {h}.")
    if timed:
        said.append("Check the times: they were made for the other video.")
    return " ".join(said)
