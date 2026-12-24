"""Conventional inpainting. No model needed, runs anywhere, and useful for telling AI problems from others."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

from .base import Backend, Sizing, Tick


class OpenCVBackend(Backend):
    id = "opencv"
    name = "Basic fill"
    context = 0.4

    def sizing(self, height: int, width: int, budget: int) -> Sizing:
        return Sizing(window=32)

    def inpaint(self, frames: np.ndarray, masks: np.ndarray, tick: Tick) -> np.ndarray:
        self.validate(frames, masks)

        def fill(i: int) -> np.ndarray:
            if not masks[i].any():
                return frames[i]
            return cv2.inpaint(frames[i], masks[i].astype(np.uint8), 4, cv2.INPAINT_TELEA)

        out = np.empty_like(frames)
        with ThreadPoolExecutor() as pool:
            for i, picture in enumerate(pool.map(fill, range(len(frames)))):
                out[i] = picture
                tick((i + 1) / len(frames))
        return out
