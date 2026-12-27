"""How far a whole job is, made from stages that each count from 0 to 1.

The stages differ a lot in cost, so each part gets an estimate: looking for scene changes is quick, rebuilding is not.
The estimates only have to be about right. They decide how the bar is divided, never what is done, and the number shown
cannot go back.

Where this computer has done the same before, the estimates are what it took then, see speeds.py. If that is so for
everything that is left, ``expected`` says how many seconds that is.
"""

from __future__ import annotations

from collections.abc import Callable

from .speeds import Speeds

PARTS = ("scan", "verify", "render", "export", "check")
COST = {"scan": 0.02, "verify": 0.002, "export": 0.1, "check": 0.02}  # For each frame. The unit is about a second.
ENGINE_COST = {"opencv": 0.02, "lama": 0.08, "sttn": 0.05, "propainter": 0.35}  # For each frame of 640x360.


def render_kind(engine: str, device: str) -> str:
    return f"render {engine} {device}"


def render_cost(engine: str, frames: int, width: int, height: int, scale: float = 1.0) -> float:
    """What is assumed if nothing is known."""
    return frames * ENGINE_COST.get(engine, 0.2) * max(0.05, width * height * scale * scale / (640 * 360))


class Course:
    def __init__(self, report: Callable[[str, float], None], speeds: Speeds | None = None, **frames: int) -> None:
        self.report, self.speeds = report, speeds or Speeds()
        self.status = getattr(report, "status", lambda **_about: None)
        self.cost = {part: COST[part] * n for part, n in frames.items()}
        self.guessed = {part for part, cost in self.cost.items() if cost}  # Parts that were never measured here.
        self.lead = 0.0  # Seconds that a model needs to get ready.
        self.now = 0.0

    def expect(self, part: str, cost: float, measured: bool = False) -> None:
        self.cost[part] = cost
        (self.guessed.discard if measured or not cost else self.guessed.add)(part)

    def expect_like(self, part: str, kind: str, pixels: float, frames: int) -> None:
        """As long as it took before, if it was measured."""
        each = self.speeds.seconds(kind, pixels)
        self.expect(part, COST[part] * frames if each is None else each * frames, each is not None)

    def __call__(self, part: str, stage: str, fraction: float, **about) -> None:
        here = PARTS.index(part)
        total = sum(self.cost.values())
        before = sum(c for p, c in self.cost.items() if PARTS.index(p) < here)
        if total > 0:
            self.now = max(self.now, min(1.0, (before + min(1.0, fraction) * self.cost.get(part, 0.0)) / total))
            doing = min(1.0, fraction) * self.cost.get(part, 0.0)
            left = sum(c for p, c in self.cost.items() if PARTS.index(p) >= here) - doing
            open_ = {p for p in self.guessed if PARTS.index(p) >= here and self.cost[p] > 0.01 * total}
            about["expected"] = None if open_ else round(left + self.lead, 1)
            if about.get("own") is not None:  # The share of what is left that belongs to this one spot.
                about["own"] = round(min(1.0, about["own"] / left), 4) if left > 0 else 1.0
        self.status(overall=round(self.now, 4), **about)
        self.report(stage, fraction)
