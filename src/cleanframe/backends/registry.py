"""Which engines exist and which one each quality setting uses."""

from __future__ import annotations

from dataclasses import dataclass

from .base import Backend
from .lama import LamaBackend
from .opencv import OpenCVBackend
from .propainter import ProPainterBackend
from .sttn import SttnBackend

BACKENDS: dict[str, type[Backend]] = {
    b.id: b for b in (OpenCVBackend, LamaBackend, SttnBackend, ProPainterBackend)
}


@dataclass(frozen=True)
class Preset:
    id: str
    label: str
    summary: str
    backend: str


PRESETS = [
    Preset("fast", "Fast", "Quick basic fill without AI. Fine for small marks on plain backgrounds.", "opencv"),
    Preset("still", "Balanced", "AI fill, one frame at a time. Sharp, but moving video may shimmer.", "lama"),
    Preset("steady", "Steady", "AI that compares nearby frames. Stable, but softer.", "sttn"),
    Preset("best", "High quality", "AI that follows motion and restores the real background when it can.", "propainter"),
]


def create(backend_id: str) -> Backend:
    return BACKENDS[backend_id]()
