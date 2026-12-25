"""Shared plumbing for engines that run on PyTorch. Importing this does not import torch."""

from __future__ import annotations

import contextlib
import gc

import numpy as np

from ..errors import OutOfMemory
from ..models.manager import folder
from .base import Backend


class TorchBackend(Backend):
    devices = ("cuda", "cpu")  # PyTorch calls AMD GPUs "cuda" too.

    def __init__(self) -> None:
        super().__init__()
        self.net = None

    def unavailable_reason(self, device: str) -> str:
        try:
            import torch
        except ImportError as exc:
            if exc.name == "torch":
                return f"{self.name} needs an AI engine, which is not installed."
            return f"The AI engine does not work: {exc}"
        except Exception as exc:  # Libraries that are missing or damaged.
            return f"The AI engine does not work: {exc}"
        if device == "cuda" and not torch.cuda.is_available():
            return "No GPU that PyTorch can use was found."
        return super().unavailable_reason(device)

    @property
    def files(self):
        return folder(self.model_id)

    def unload(self) -> None:
        self.net = None
        if self.device == "cuda":
            import torch

            gc.collect()
            torch.cuda.empty_cache()
        super().unload()

    def free_cache(self) -> None:
        if self.device == "cuda":
            import torch

            torch.cuda.empty_cache()

    @contextlib.contextmanager
    def running(self):
        """No gradients, and device out-of-memory reported as ``OutOfMemory`` after freeing what it held."""
        import torch

        try:
            with torch.inference_mode():
                yield torch
        except torch.OutOfMemoryError as exc:
            exc.__traceback__ = None  # Its frames would keep the failed tensors alive.
        else:
            return
        gc.collect()
        torch.cuda.empty_cache()
        raise OutOfMemory("The GPU ran out of memory.", "Close other programs that use the GPU and try again.")

    def to_tensor(self, frames: np.ndarray):
        """uint8 (T, H, W, 3) to float32 (T, 3, H, W) in 0..1 on the device."""
        import torch

        return torch.from_numpy(frames).to(self.device).permute(0, 3, 1, 2).float().div_(255)

    @staticmethod
    def to_uint8(tensor) -> np.ndarray:
        """float (T, 3, H, W) in 0..1 to uint8 (T, H, W, 3)."""
        return tensor.float().clamp(0, 1).mul(255).round().byte().permute(0, 2, 3, 1).cpu().numpy()
