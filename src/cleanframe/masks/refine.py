"""Turning a painted area into the two masks reconstruction needs.

* The *removal mask* is binary. It tells the model which pixels not to trust, so it must reach past outlines,
  shadows, glow and compression halos around text.
* The *blend alpha* decides how much of the model's answer is composited over the original. It is solid over the
  painted area and fades to zero inside the removal mask, so every blended pixel was really reconstructed.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class RefineSettings:
    """In video pixels. ``expand`` may be negative to shrink the painted area."""

    expand: int = 4
    feather: int = 3

    @classmethod
    def for_height(cls, height: int) -> RefineSettings:
        """Text halos scale with resolution, so the defaults do too."""
        return cls(expand=max(2, round(height / 270)), feather=max(1, round(height / 360)))


@dataclass(frozen=True)
class AreaSettings:
    """Everything the user can choose about how one area is repaired."""

    backend: str = "propainter"
    expand: int = 4
    feather: int = 3
    context: float = 1.0
    window: int = 0  # 0 lets CleanFrame decide.

    @property
    def refine(self) -> RefineSettings:
        return RefineSettings(self.expand, self.feather)


def _grow(mask: np.ndarray, px: int) -> np.ndarray:
    if px == 0:
        return mask
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * abs(px) + 1, 2 * abs(px) + 1))
    op = cv2.dilate if px > 0 else cv2.erode
    return op(mask, kernel, borderType=cv2.BORDER_CONSTANT, borderValue=0)


def removal_mask(painted: np.ndarray, settings: RefineSettings) -> np.ndarray:
    core = _grow(painted.astype(np.uint8), settings.expand)
    return _grow(core, max(0, settings.feather)).astype(bool)


def blend_alpha(painted: np.ndarray, settings: RefineSettings) -> np.ndarray:
    core = _grow(painted.astype(np.uint8), settings.expand)
    if settings.feather <= 0:
        return core.astype(np.float32)
    distance = cv2.distanceTransform(1 - core, cv2.DIST_L2, 5)
    alpha = np.clip(1 - distance / (settings.feather + 1), 0, 1).astype(np.float32)
    alpha[~removal_mask(painted, settings)] = 0
    return alpha
