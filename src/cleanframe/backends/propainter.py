"""ProPainter: estimates motion, moves real background pixels along it, then fills what no frame ever showed.

Its code and weights are licensed for non-commercial use only. They are downloaded separately on request and
never shipped with CleanFrame. This file only drives the published modules; the order of steps follows the
authors' paper and inference script.
"""

from __future__ import annotations

import contextlib
import io
import sys
import warnings

import numpy as np

from .base import Sizing, Tick
from .temporal import frame_groups
from .torch_base import TorchBackend

REFERENCE_EVERY = 10
NEIGHBOURS = 5
RAFT_STEPS = 20
MIN_WINDOW = 24
# Peak memory in bytes, fitted to measurements: FIXED + pixels * (BASE + frames * FRAME + pixels * SQUARE).
# The square comes from attention, which compares every place with a summary of the whole picture.
FIXED, BASE, FRAME, SQUARE = 120e6, 4500, 130, 0.0037
SLACK = 1.3  # PyTorch's memory pool loses some to fragmentation.


class ProPainterBackend(TorchBackend):
    id = "propainter"
    name = "ProPainter"
    temporal = True
    model_id = "propainter"

    def _load(self, device: str) -> None:
        import torch

        root = self.files
        source = str(root / "source")
        # The package uses top-level names "model" and "RAFT", so it is only importable while loading.
        warnings.filterwarnings("ignore", category=FutureWarning, module=r"RAFT|model")
        sys.path.insert(0, source)
        version = torch.__version__
        torch.__version__ = version.split("+")[0]  # Its version check cannot read "2.15.0+rocm10.2.0".
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                from model.modules.flow_comp_raft import RAFT_bi
                from model.propainter import InpaintGenerator
                from model.recurrent_flow_completion import RecurrentFlowCompleteNet

                raft = RAFT_bi(str(root / "raft-things.pth"), device)
                flow = RecurrentFlowCompleteNet(str(root / "recurrent_flow_completion.pth"))
                painter = InpaintGenerator(model_path=str(root / "ProPainter.pth"))
        finally:
            sys.path.remove(source)
            torch.__version__ = version
        self.half = device == "cuda"
        dtype = torch.float16 if self.half else torch.float32
        self.net = (raft.eval(), flow.eval().to(device, dtype), painter.eval().to(device, dtype))

    def estimate_memory(self, frames: int, height: int, width: int) -> int:
        pixels = height * width
        return int(SLACK * (FIXED + pixels * (BASE + frames * FRAME + pixels * SQUARE)))

    def sizing(self, height: int, width: int, budget: int) -> Sizing:
        def frames_at(scale: float) -> int:
            pixels = height * width * scale * scale
            return int(((budget / SLACK - FIXED) / pixels - BASE - pixels * SQUARE) / FRAME)

        scale = 1.0
        while frames_at(scale) < MIN_WINDOW and scale > 0.2:
            scale -= 0.05
        window = int(np.clip(frames_at(scale), MIN_WINDOW, 80))
        return Sizing(window=window, overlap=min(10, window // 3), lead=10, scale=round(scale, 2))

    def inpaint(self, frames: np.ndarray, masks: np.ndarray, tick: Tick) -> np.ndarray:
        self.validate(frames, masks)
        if len(frames) == 1:  # Motion needs two frames; a repeated still gives it none.
            return self.inpaint(np.repeat(frames, 2, 0), np.repeat(masks, 2, 0), tick)[:1]
        t, h, w = masks.shape
        pad = (0, -w % 8, 0, -h % 8)
        raft, completer, painter = self.net
        with self.running() as torch:
            F = torch.nn.functional
            images = F.pad(self.to_tensor(frames), pad, mode="reflect")[None] * 2 - 1
            holes = F.pad(torch.from_numpy(masks).to(self.device)[:, None].float(), pad, mode="replicate")[None]
            ph, pw = images.shape[-2:]

            # Matching compares every place with every other, so its memory grows with the square of the picture size.
            # Four pairs at 640,000 pixels was the fastest measured; larger batches only take more memory.
            clip = int(np.clip(4 * (640_000 / (pw * ph)) ** 2, 1, 12))
            forward, backward = [], []
            for f in range(0, t - 1, clip):
                a, b = raft(images[:, f : min(t, f + clip + 1)], iters=RAFT_STEPS)
                forward.append(a)
                backward.append(b)
                tick(0.35 * min(1.0, (f + clip) / t))
            flows = torch.cat(forward, 1), torch.cat(backward, 1)
            del forward, backward, a, b

            if self.half:
                images, holes = images.half(), holes.half()
                flows = flows[0].half(), flows[1].half()
            completed, _ = completer.forward_bidirect_flow(flows, holes)
            flows = completer.combine_flow(flows, completed, holes)
            del completed
            tick(0.4)

            moved, missing = painter.img_propagation(images * (1 - holes), flows, holes, "nearest")
            images = images * (1 - holes) + moved.view(1, t, 3, ph, pw) * holes
            missing = missing.view(1, t, 1, ph, pw)
            del moved
            tick(0.45)

            total = torch.zeros(t, 3, ph, pw, device=self.device)
            weight = torch.zeros(t, 1, 1, 1, device=self.device)
            for f, near, far in frame_groups(t, NEIGHBOURS, REFERENCE_EVERY):
                pick = near + far
                local = flows[0][:, near[:-1]], flows[1][:, near[:-1]]
                result = painter(images[:, pick], local, holes[:, pick], missing[:, pick], len(near))
                share = torch.tensor([1.0 / (1 + abs(i - f)) for i in near], device=self.device).view(-1, 1, 1, 1)
                total[near] += result.view(-1, 3, ph, pw).float() * share
                weight[near] += share
                tick(0.45 + 0.55 * min(1.0, (f + NEIGHBOURS) / t))
            filled = self.to_uint8(((total / weight + 1) / 2)[:, :, :h, :w])
        out = frames.copy()
        out[masks] = filled[masks]
        return out
