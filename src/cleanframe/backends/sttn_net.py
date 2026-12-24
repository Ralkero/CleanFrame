"""STTN generator network, inference only.

Adapted from https://github.com/researchmm/STTN (model/sttn.py), MIT License. See THIRD_PARTY_LICENSES.md.
Module names match the released weights. One upstream detail is kept on purpose: the original attention
computes a mask but never applies it (an out-of-place ``masked_fill``), and the weights were trained that way.
"""

from __future__ import annotations

import math

import torch
import torch.nn.functional as F
from torch import nn

PATCHES = ((108, 60), (36, 20), (18, 10), (9, 5))
WIDTH, HEIGHT = 432, 240


def _lrelu() -> nn.LeakyReLU:
    return nn.LeakyReLU(0.2, inplace=True)


class Upscale(nn.Module):
    def __init__(self, inputs: int, outputs: int) -> None:
        super().__init__()
        self.conv = nn.Conv2d(inputs, outputs, 3, padding=1)

    def forward(self, x):
        return self.conv(F.interpolate(x, scale_factor=2, mode="bilinear", align_corners=True))


class Attention(nn.Module):
    def __init__(self, dim: int) -> None:
        super().__init__()
        self.query_embedding = nn.Conv2d(dim, dim, 1)
        self.value_embedding = nn.Conv2d(dim, dim, 1)
        self.key_embedding = nn.Conv2d(dim, dim, 1)
        self.output_linear = nn.Sequential(nn.Conv2d(dim, dim, 3, padding=1), _lrelu())

    def forward(self, x):
        t, c, h, w = x.shape
        n = len(PATCHES)
        outputs = []
        parts = [m(x).chunk(n, dim=1) for m in (self.query_embedding, self.key_embedding, self.value_embedding)]
        for (pw, ph), *qkv in zip(PATCHES, *parts, strict=True):
            rows, cols, d = h // ph, w // pw, c // n
            q, k, v = (
                y.reshape(t, d, rows, ph, cols, pw).permute(0, 2, 4, 1, 3, 5).reshape(t * rows * cols, d * ph * pw)
                for y in qkv
            )
            y = torch.softmax(q @ k.T / math.sqrt(q.shape[-1]), dim=-1) @ v
            y = y.view(t, rows, cols, d, ph, pw).permute(0, 3, 1, 4, 2, 5)
            outputs.append(y.reshape(t, d, h, w))
        return self.output_linear(torch.cat(outputs, 1))


class DilatedConv(nn.Conv2d):
    """A 3x3 convolution with dilation 2, computed as four ordinary ones on interleaved pixels.

    The result is the same. On RDNA4 the direct form has no tuned kernel in ROCm 10.2 and falls back to one that
    is about 50 times slower (300 ms against 6 ms for one layer).
    """

    def __init__(self, dim: int) -> None:
        super().__init__(dim, dim, 3, padding=1)

    def forward(self, x):
        n, c, h, w = x.shape
        x = x.view(n, c, h // 2, 2, w // 2, 2).permute(0, 3, 5, 1, 2, 4).reshape(n * 4, c, h // 2, w // 2)
        x = super().forward(x)
        return x.view(n, 2, 2, c, h // 2, w // 2).permute(0, 3, 4, 1, 5, 2).reshape(n, c, h, w)


class FeedForward(nn.Module):
    def __init__(self, dim: int) -> None:
        super().__init__()
        self.conv = nn.Sequential(
            DilatedConv(dim), _lrelu(), nn.Conv2d(dim, dim, 3, padding=1), _lrelu()
        )

    def forward(self, x):
        return self.conv(x)


class Block(nn.Module):
    def __init__(self, dim: int) -> None:
        super().__init__()
        self.attention = Attention(dim)
        self.feed_forward = FeedForward(dim)

    def forward(self, x):
        x = x + self.attention(x)
        return x + self.feed_forward(x)


class Generator(nn.Module):
    def __init__(self, dim: int = 256, depth: int = 8) -> None:
        super().__init__()
        self.transformer = nn.Sequential(*(Block(dim) for _ in range(depth)))
        self.encoder = nn.Sequential(
            nn.Conv2d(3, 64, 3, stride=2, padding=1), _lrelu(),
            nn.Conv2d(64, 64, 3, padding=1), _lrelu(),
            nn.Conv2d(64, 128, 3, stride=2, padding=1), _lrelu(),
            nn.Conv2d(128, dim, 3, padding=1), _lrelu(),
        )
        self.decoder = nn.Sequential(
            Upscale(dim, 128), _lrelu(),
            nn.Conv2d(128, 64, 3, padding=1), _lrelu(),
            Upscale(64, 64), _lrelu(),
            nn.Conv2d(64, 3, 3, padding=1),
        )
