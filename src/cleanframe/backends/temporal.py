"""Choosing which frames a video model looks at together."""

from __future__ import annotations


def frame_groups(total: int, reach: int = 5, every: int = 10) -> list[tuple[int, list[int], list[int]]]:
    """``(centre, near, far)`` for each step through a window: consecutive frames to fill, and distant references.

    All groups have the same number of frames when the window is long enough. ROCm compiles kernels for each new
    batch size, so varying it would cost seconds per variation.
    """
    size = min(total, 2 * reach + 1)
    wanted = min(total - size, max(0, total // every - 1))
    groups = []
    for centre in range(0, total, reach):
        first = min(max(0, centre - reach), total - size)
        near = list(range(first, first + size))
        rest = [i for i in range(total) if not first <= i < first + size]
        far = [rest[(2 * k + 1) * len(rest) // (2 * wanted)] for k in range(wanted)]
        groups.append((centre, near, far))
    return groups
