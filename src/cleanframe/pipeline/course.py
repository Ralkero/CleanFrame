"""How far a whole job is, made from stages that each count from 0 to 1.

The stages differ a lot in cost, so each part gets an estimate: looking for scene changes is quick, rebuilding is not.
The estimates only have to be about right. They decide how the bar is divided, never what is done, and the number shown
cannot go back.
"""

from __future__ import annotations

from collections.abc import Callable

PARTS = ("scan", "verify", "render", "export", "check")
COST = {"scan": 0.02, "verify": 0.002, "export": 0.1, "check": 0.02}  # For each frame. The unit is about a second.
ENGINE_COST = {"opencv": 0.02, "lama": 0.08, "sttn": 0.05, "propainter": 0.35}  # For each frame of 640x360.


def render_cost(engine: str, frames: int, width: int, height: int, scale: float = 1.0) -> float:
    return frames * ENGINE_COST.get(engine, 0.2) * max(0.05, width * height * scale * scale / (640 * 360))


class Course:
    def __init__(self, report: Callable[[str, float], None], **frames: int) -> None:
        self.report = report
        self.status = getattr(report, "status", lambda **_about: None)
        self.cost = {part: COST[part] * n for part, n in frames.items()}
        self.now = 0.0

    def expect(self, part: str, cost: float) -> None:
        self.cost[part] = cost

    def __call__(self, part: str, stage: str, fraction: float, **about) -> None:
        here = PARTS.index(part)
        total = sum(self.cost.values())
        before = sum(c for p, c in self.cost.items() if PARTS.index(p) < here)
        if total > 0:
            self.now = max(self.now, min(1.0, (before + min(1.0, fraction) * self.cost.get(part, 0.0)) / total))
        self.status(overall=round(self.now, 4), **about)
        self.report(stage, fraction)
