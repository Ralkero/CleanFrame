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


@dataclass(frozen=True, eq=False)
class Refined:
    """What becomes of a painted area. This is what engines and exports use, and what the viewer draws."""

    core: np.ndarray  # The paint after growing or shrinking: fully replaced.
    hole: np.ndarray  # Every pixel that is made up anew.
    alpha: np.ndarray  # How strongly each is blended in, 0 to 1.


def _grow(mask: np.ndarray, px: int) -> np.ndarray:
    if px == 0:
        return mask
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * abs(px) + 1, 2 * abs(px) + 1))
    op = cv2.dilate if px > 0 else cv2.erode
    return op(mask, kernel, borderType=cv2.BORDER_CONSTANT, borderValue=0)


def refined(painted: np.ndarray, settings: RefineSettings, protected: np.ndarray | None = None) -> Refined:
    """``protected`` pixels win over everything: they are neither replaced nor blended, however far the paint grows."""
    core = _grow(painted.astype(np.uint8), settings.expand)
    if settings.feather <= 0:
        hole, alpha = core.astype(bool), core.astype(np.float32)
    else:
        hole = _grow(core, settings.feather).astype(bool)
        distance = cv2.distanceTransform(1 - core, cv2.DIST_L2, 5)
        alpha = np.clip(1 - distance / (settings.feather + 1), 0, 1).astype(np.float32)
        alpha[~hole] = 0
    core = core.astype(bool)
    if protected is not None and protected.any():
        for part in (core, hole, alpha):
            part[protected] = 0
    return Refined(core, hole, alpha)


def removal_mask(painted: np.ndarray, settings: RefineSettings, protected: np.ndarray | None = None) -> np.ndarray:
    return refined(painted, settings, protected).hole


def blend_alpha(painted: np.ndarray, settings: RefineSettings, protected: np.ndarray | None = None) -> np.ndarray:
    return refined(painted, settings, protected).alpha


def reach_text(settings: RefineSettings) -> str:
    """In words: how far past the paint the picture changes."""
    solid, soft = settings.expand, max(0, settings.feather)
    far = solid + soft

    def px(n: int) -> str:
        return f"{n} pixel{'s' * (n != 1)}"

    if solid >= 0:
        if not far:
            return "Exactly the pixels you paint are replaced."
        parts = [f"{px(solid)} fully replaced"] * (solid > 0) + [f"{px(soft)} of soft edge"] * (soft > 0)
        return f"The picture changes up to {px(far)} beyond your paint: {' and '.join(parts)}."
    text = f"Your paint is made {px(-solid)} smaller on every side. Thinner strokes disappear."
    if far > 0:
        return f"{text} With the soft edge, the picture still changes up to {px(far)} beyond your paint."
    return f"{text} Nothing outside your paint changes."
