"""Which pixels a brush stroke or an outline covers, by one rule: a pixel belongs to it if its centre does.

Coordinates are continuous video pixels: the first pixel reaches from 0 to 1 and has its centre at 0.5. A brush of ``n``
pixels covers exactly ``n`` pixels in both directions, wherever it is put down, because its centre moves on the pixel
grid: on the middle of a pixel for odd sizes, on a corner for even ones. The cursor is drawn at ``spot`` as well, so it
shows what will be painted.
"""

from __future__ import annotations

import numpy as np

Point = tuple[float, float]


def brush_size(diameter: float) -> int:
    return max(1, round(diameter))


def spot(p: Point, diameter: float) -> Point:
    """Where a brush of this size really sits when the pointer is at ``p``."""
    if brush_size(diameter) % 2:
        return float(np.floor(p[0])) + 0.5, float(np.floor(p[1])) + 0.5
    return float(np.floor(p[0] + 0.5)), float(np.floor(p[1] + 0.5))


def segment(bitmap: np.ndarray, a: Point, b: Point, diameter: float, value: int) -> None:
    """Everything within half a diameter of the line from ``a`` to ``b``."""
    height, width = bitmap.shape
    r = brush_size(diameter) / 2
    (ax, ay), (bx, by) = a, b
    top = max(0, int(np.ceil(min(ay, by) - r - 0.5)))
    bottom = min(height, int(np.floor(max(ay, by) + r - 0.5)) + 1)
    if top >= bottom:
        return
    # The shape is convex, so every row of it is one stretch: from the leftmost to the rightmost of its three parts.
    y = np.arange(top, bottom) + 0.5
    low, high = np.full(len(y), np.inf), np.full(len(y), -np.inf)
    for cx, cy in (a, b):
        half = r * r - (y - cy) ** 2
        on = half >= 0
        half = np.sqrt(half[on])
        low[on], high[on] = np.minimum(low[on], cx - half), np.maximum(high[on], cx + half)
    length = float(np.hypot(bx - ax, by - ay))
    if length > 0:
        nx, ny = -(by - ay) / length * r, (bx - ax) / length * r
        corners = [(ax + nx, ay + ny), (bx + nx, by + ny), (bx - nx, by - ny), (ax - nx, ay - ny)]
        for (x0, y0), (x1, y1) in zip(corners, corners[1:] + corners[:1], strict=True):
            if y0 != y1:
                on = (y >= min(y0, y1)) & (y <= max(y0, y1))
                x = x0 + (y[on] - y0) * (x1 - x0) / (y1 - y0)
                low[on], high[on] = np.minimum(low[on], x), np.maximum(high[on], x)
    seen = low <= high
    first = np.clip(np.ceil(low[seen] - 0.5 - 1e-9), 0, width).astype(int)
    last = np.clip(np.floor(high[seen] - 0.5 + 1e-9) + 1, 0, width).astype(int)
    for row, x0, x1 in zip(np.flatnonzero(seen) + top, first, last, strict=True):
        if x0 < x1:
            bitmap[row, x0:x1] = value


def outline(bitmap: np.ndarray, points: list[Point], value: int) -> None:
    """The inside of a closed outline. One that crosses itself is filled everywhere, as people expect of a lasso."""
    height, width = bitmap.shape
    p = np.asarray(points, np.float64)
    x0, x1 = max(0, int(np.floor(p[:, 0].min()))), min(width, int(np.ceil(p[:, 0].max())))
    y0, y1 = max(0, int(np.floor(p[:, 1].min()))), min(height, int(np.ceil(p[:, 1].max())))
    if x0 >= x1 or y0 >= y1:
        return
    # Every edge adds or takes away one from its right side on. What does not add up to zero is inside.
    turns = np.zeros((y1 - y0, x1 - x0 + 1), np.int32)
    q = np.roll(p, -1, axis=0)
    for (ax, ay), (bx, by) in zip(p, q, strict=True):
        if ay == by:
            continue
        way = 1 if by > ay else -1
        rows = np.arange(max(y0, int(np.ceil(min(ay, by) - 0.5))), min(y1, int(np.ceil(max(ay, by) - 0.5))))
        if not len(rows):
            continue
        x = ax + (rows + 0.5 - ay) * (bx - ax) / (by - ay)
        turns[rows - y0, np.clip(np.ceil(x - 0.5).astype(int), x0, x1) - x0] += way
    inside = np.cumsum(turns, axis=1)[:, :-1] != 0
    bitmap[y0:y1, x0:x1][inside] = value
