"""The contract every reconstruction engine follows."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from ..errors import ModelUnavailable

Tick = Callable[[float], None]
"""Called with 0..1 during inference. Raises ``Cancelled`` to stop, and may block while paused."""


@dataclass(frozen=True)
class Sizing:
    """How to feed a crop to an engine within a memory budget.

    ``scale`` below 1 means the crop is reconstructed smaller and enlarged afterwards.
    """

    window: int
    overlap: int = 0
    lead: int = 0
    scale: float = 1.0


class Backend(ABC):
    id: str
    name: str
    temporal: bool = False  # Uses neighbouring frames.
    model_id: str | None = None  # Entry in the model catalog.
    devices: tuple[str, ...] = ("cpu",)
    context: float = 1.0  # Multiplies how much surrounding picture is included.

    def __init__(self) -> None:
        self.device: str | None = None

    def unavailable_reason(self, device: str) -> str:
        """Empty when the engine can run, otherwise why not, in words for the user."""
        if self.model_id:
            from ..models import CATALOG, installed

            if not installed(self.model_id):
                return f"{CATALOG[self.model_id].name} is not installed yet."
        if device not in self.devices:
            return f"{self.name} cannot run on {device}."
        return ""

    def load(self, device: str) -> None:
        if reason := self.unavailable_reason(device):
            raise ModelUnavailable(reason, "Open AI components to install or repair it, or choose another quality "
                                           "setting.")
        if self.device != device:
            self.unload()
            self._load(device)
            self.device = device

    def _load(self, device: str) -> None:  # noqa: B027 - optional hook
        pass

    def unload(self) -> None:
        self.device = None

    def free_cache(self) -> None:  # noqa: B027 - optional hook
        """Return unused memory to the device, before trying again with less."""

    @abstractmethod
    def sizing(self, height: int, width: int, budget: int) -> Sizing:
        """Choose window length and scale for a crop, given memory in bytes."""

    def estimate_memory(self, frames: int, height: int, width: int) -> int:
        """Rough peak device memory in bytes."""
        return 0

    @staticmethod
    def validate(frames: np.ndarray, masks: np.ndarray) -> None:
        if frames.ndim != 4 or frames.shape[-1] != 3 or frames.dtype != np.uint8:
            raise ValueError(f"frames must be uint8 (T, H, W, 3), got {frames.dtype} {frames.shape}")
        if masks.shape != frames.shape[:3] or masks.dtype != bool:
            raise ValueError(f"masks must be bool {frames.shape[:3]}, got {masks.dtype} {masks.shape}")

    @abstractmethod
    def inpaint(self, frames: np.ndarray, masks: np.ndarray, tick: Tick) -> np.ndarray:
        """Reconstruct masked pixels. Takes and returns RGB uint8 ``(T, H, W, 3)``.

        Unmasked pixels are returned unchanged. Raises ``OutOfMemory`` if the device runs out.
        """
