"""LaMa: strong single-picture inpainting, applied to each frame on its own."""

from __future__ import annotations

import numpy as np

from .base import Sizing, Tick
from .torch_base import TorchBackend

BYTES_FIXED = 400_000_000
BYTES_PER_PIXEL = 950  # Measured 810 to 880; see BENCHMARKS.md.
BATCH_PIXELS = 1_300_000  # Larger batches are no faster, and need far more memory while the GPU library tunes itself.


class LamaBackend(TorchBackend):
    id = "lama"
    name = "LaMa"
    model_id = "lama"
    batch = 1

    def _load(self, device: str) -> None:
        from .lama_net import load_generator

        self.net = load_generator(self.files / "big-lama.pt").to(device)

    def estimate_memory(self, frames: int, height: int, width: int) -> int:
        return BYTES_FIXED + frames * height * width * BYTES_PER_PIXEL

    def sizing(self, height: int, width: int, budget: int) -> Sizing:
        room = min((budget - BYTES_FIXED) // BYTES_PER_PIXEL, BATCH_PIXELS)
        self.batch = int(np.clip(room // (height * width), 1, 8))
        return Sizing(window=16)

    def inpaint(self, frames: np.ndarray, masks: np.ndarray, tick: Tick) -> np.ndarray:
        self.validate(frames, masks)
        out = frames.copy()
        todo = np.flatnonzero(masks.any(axis=(1, 2)))
        h, w = frames.shape[1:3]
        pad = (0, -w % 8, 0, -h % 8)
        with self.running() as torch:
            for k in range(0, len(todo), self.batch):
                ids = todo[k : k + self.batch]
                image = torch.nn.functional.pad(self.to_tensor(frames[ids]), pad, mode="reflect")
                mask = torch.from_numpy(masks[ids]).to(self.device)[:, None].float()
                mask = torch.nn.functional.pad(mask, pad, mode="reflect")
                out[ids] = self.to_uint8(self.net(image, mask)[:, :, :h, :w])
                tick(min(1.0, (k + self.batch) / len(todo)))
        out[~masks] = frames[~masks]
        return out
