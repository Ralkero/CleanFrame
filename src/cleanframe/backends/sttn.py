"""STTN: reconstructs from neighbouring frames with a transformer. Fast and permissively licensed, but it only
works at 432x240, so crops are split into tiles near that size."""

from __future__ import annotations

import numpy as np

from .base import Sizing, Tick
from .temporal import frame_groups
from .torch_base import TorchBackend

NEIGHBOURS = 5
REFERENCE_EVERY = 10
BYTES_FIXED = 1_500_000_000
BYTES_PER_FRAME = 12_000_000


class SttnBackend(TorchBackend):
    id = "sttn"
    name = "STTN"
    temporal = True
    model_id = "sttn"

    def _load(self, device: str) -> None:
        import torch

        from .sttn_net import Generator

        state = torch.load(self.files / "sttn.pth", map_location="cpu", weights_only=True)["netG"]
        net = Generator()
        net.load_state_dict(state)
        self.net = net.eval().to(device)

    def estimate_memory(self, frames: int, height: int, width: int) -> int:
        return BYTES_FIXED + frames * BYTES_PER_FRAME

    def sizing(self, height: int, width: int, budget: int) -> Sizing:
        window = int(np.clip((budget - BYTES_FIXED) // BYTES_PER_FRAME, 20, 100))
        return Sizing(window=window, overlap=min(10, window // 3), lead=15)

    @staticmethod
    def tiles(height: int, width: int) -> list[tuple[int, int, int, int]]:
        """Overlapping ``x, y, w, h`` tiles with STTN's 9:5 shape, covering the crop at close to native scale."""

        def starts(total: int, size: int) -> list[int]:
            if size >= total:
                return [0]
            n = int(np.ceil((total - size) / (size * 0.75))) + 1
            return [round(k * (total - size) / (n - 1)) for k in range(n)]

        # Tiles of 1.5x model size keep detail acceptable without multiplying the work for large crops.
        th = min(height, 360)
        tw = min(width, round(th * 9 / 5))
        return [(x, y, tw, th) for y in starts(height, th) for x in starts(width, tw)]

    def inpaint(self, frames: np.ndarray, masks: np.ndarray, tick: Tick) -> np.ndarray:
        self.validate(frames, masks)
        t, h, w = masks.shape
        tiles = [b for b in self.tiles(h, w) if masks[:, b[1] : b[1] + b[3], b[0] : b[0] + b[2]].any()]
        total = np.zeros((t, h, w, 3), np.float32)
        weight = np.zeros((h, w, 1), np.float32)
        for n, (x, y, tw, th) in enumerate(tiles):
            rows, cols = slice(y, y + th), slice(x, x + tw)
            result = self._tile(frames[:, rows, cols], masks[:, rows, cols],
                                lambda f, n=n: tick((n + f) / len(tiles)))
            ramp = np.minimum.outer(_ramp(th), _ramp(tw))[..., None]
            total[:, rows, cols] += result * ramp
            weight[rows, cols] += ramp
        out = frames.copy()
        filled = np.rint(total / np.maximum(weight, 1e-6)).clip(0, 255).astype(np.uint8)
        out[masks] = filled[masks]
        return out

    def _tile(self, frames: np.ndarray, masks: np.ndarray, tick: Tick) -> np.ndarray:
        from .sttn_net import HEIGHT, WIDTH

        t, h, w = masks.shape
        with self.running() as torch:
            F = torch.nn.functional
            hole = torch.from_numpy(masks).to(self.device)[:, None].float()
            hole = (F.interpolate(hole, (HEIGHT, WIDTH), mode="area") > 0).float()
            hole = F.max_pool2d(hole, 3, 1, 1)
            image = F.interpolate(self.to_tensor(frames), (HEIGHT, WIDTH), mode="bilinear", antialias=True)
            image = (image * 2 - 1) * (1 - hole)
            feats = torch.cat([self.net.encoder(c) for c in image.split(16)])
            total = torch.zeros(t, 3, HEIGHT, WIDTH, device=self.device)
            weight = torch.zeros(t, 1, 1, 1, device=self.device)
            for f, near, far in frame_groups(t, NEIGHBOURS, REFERENCE_EVERY):
                decoded = torch.tanh(self.net.decoder(self.net.transformer(feats[near + far])[: len(near)]))
                # Frames near the middle of a group had the most neighbours, so they count more.
                share = torch.tensor([1.0 / (1 + abs(i - f)) for i in near], device=self.device).view(-1, 1, 1, 1)
                total[near] += decoded * share
                weight[near] += share
                tick(min(1.0, (f + NEIGHBOURS) / t))
            result = (total / weight + 1) / 2
            return self.to_uint8(F.interpolate(result, (h, w), mode="bicubic", align_corners=False))


def _ramp(n: int) -> np.ndarray:
    """Weights that fall off towards both ends, so overlapping tiles blend."""
    edge = np.minimum(np.arange(1, n + 1), np.arange(n, 0, -1)).astype(np.float32)
    return np.minimum(edge / max(1, n // 8), 1)
