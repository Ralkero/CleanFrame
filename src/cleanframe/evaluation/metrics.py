"""Quality measured only where something was removed, so untouched background cannot flatter the score.

Frames are RGB uint8 ``(T, H, W, 3)`` and masks bool ``(T, H, W)``.
"""

from __future__ import annotations

import cv2
import numpy as np


def psnr(result: np.ndarray, truth: np.ndarray, masks: np.ndarray) -> float:
    diff = result[masks].astype(np.float32) - truth[masks]
    mse = float((diff**2).mean())
    return 99.0 if mse == 0 else float(10 * np.log10(255**2 / mse))


def ssim(result: np.ndarray, truth: np.ndarray, masks: np.ndarray) -> float:
    """Mean of the SSIM map over masked pixels."""
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    scores = []

    def blur(x: np.ndarray) -> np.ndarray:
        return cv2.GaussianBlur(x, (11, 11), 1.5)

    for r, g, m in zip(result, truth, masks, strict=True):
        if not m.any():
            continue
        a, b = (cv2.cvtColor(x, cv2.COLOR_RGB2GRAY).astype(np.float32) for x in (r, g))
        ma, mb = blur(a), blur(b)
        va, vb, cov = blur(a * a) - ma**2, blur(b * b) - mb**2, blur(a * b) - ma * mb
        score = ((2 * ma * mb + c1) * (2 * cov + c2)) / ((ma**2 + mb**2 + c1) * (va + vb + c2))
        scores.append(float(score[m].mean()))
    return float(np.mean(scores))


def flicker(result: np.ndarray, truth: np.ndarray, masks: np.ndarray) -> float:
    """Temporal error: how far frame-to-frame change departs from the true change. 0 is perfect, in 8-bit levels.

    A reconstruction that is wrong but steady scores low; one that shimmers scores high.
    """
    values = []
    for t in range(1, len(result)):
        m = masks[t] & masks[t - 1]
        if m.any():
            change = result[t][m].astype(np.int16) - result[t - 1][m]
            real = truth[t][m].astype(np.int16) - truth[t - 1][m]
            values.append(np.abs(change - real).mean())
    return float(np.mean(values))


def warp_error(result: np.ndarray, truth: np.ndarray, masks: np.ndarray) -> float:
    """Follow the true motion from one frame to the next and measure how much the reconstruction changed."""
    grid = np.stack(np.meshgrid(np.arange(truth.shape[2]), np.arange(truth.shape[1])), -1).astype(np.float32)
    flow_engine = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    values = []
    grey = [cv2.cvtColor(f, cv2.COLOR_RGB2GRAY) for f in truth]
    for t in range(1, len(result)):
        where = grid + flow_engine.calc(grey[t], grey[t - 1], None)
        moved = cv2.remap(result[t - 1], where, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        real = cv2.remap(truth[t - 1], where, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        # Only where the flow itself is trustworthy on the real footage.
        good = masks[t] & (np.abs(real.astype(np.int16) - truth[t]).mean(-1) < 8)
        if good.any():
            values.append(np.abs(moved[good].astype(np.int16) - result[t][good]).mean())
    return float(np.mean(values)) if values else float("nan")


def outside_change(result: np.ndarray, source: np.ndarray, masks: np.ndarray) -> int:
    """Largest change to any pixel that should have been left alone."""
    keep = ~masks
    return int(np.abs(result[keep].astype(np.int16) - source[keep]).max(initial=0))


def summary(result: np.ndarray, truth: np.ndarray, masks: np.ndarray) -> dict[str, float]:
    return {
        "psnr": round(psnr(result, truth, masks), 2),
        "ssim": round(ssim(result, truth, masks), 4),
        "flicker": round(flicker(result, truth, masks), 2),
        "warp_error": round(warp_error(result, truth, masks), 2),
    }
