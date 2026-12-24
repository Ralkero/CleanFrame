"""LaMa's generator network, inference only.

Adapted from https://github.com/advimman/lama (saicinpainting/training/modules/ffc.py), Apache License 2.0.
See THIRD_PARTY_LICENSES.md. Module names match the released ``big-lama`` weights. The published file is
TorchScript, which PyTorch has deprecated and whose optimiser recompiled GPU kernels for up to a minute whenever
the picture size changed, so only its weights are used.
"""

from __future__ import annotations

import torch
import torch.nn.functional as F
from torch import nn


class FourierUnit(nn.Module):
    def __init__(self, dim: int) -> None:
        super().__init__()
        self.conv_layer = nn.Conv2d(dim * 2, dim * 2, 1, bias=False)
        self.bn = nn.BatchNorm2d(dim * 2)

    def forward(self, x):
        n, c, h, w = x.shape
        f = torch.fft.rfftn(x, dim=(-2, -1), norm="ortho")
        f = torch.stack((f.real, f.imag), dim=2).view(n, c * 2, h, -1)  # Interleaved real and imaginary channels.
        f = F.relu(self.bn(self.conv_layer(f)))
        f = f.view(n, c, 2, h, -1)
        return torch.fft.irfftn(torch.complex(f[:, :, 0].contiguous(), f[:, :, 1].contiguous()), s=(h, w),
                                dim=(-2, -1), norm="ortho")


class SpectralTransform(nn.Module):
    def __init__(self, inputs: int, outputs: int) -> None:
        super().__init__()
        half = outputs // 2
        self.conv1 = nn.Sequential(nn.Conv2d(inputs, half, 1, bias=False), nn.BatchNorm2d(half), nn.ReLU())
        self.fu = FourierUnit(half)
        self.conv2 = nn.Conv2d(half, outputs, 1, bias=False)

    def forward(self, x):
        x = self.conv1(x)
        return self.conv2(x + self.fu(x))


class FFC(nn.Module):
    """Convolution split into a local branch and a global branch that works on frequencies."""

    def __init__(self, inputs: tuple[int, int], outputs: tuple[int, int], kernel: int, stride: int, pad: int) -> None:
        super().__init__()
        (il, ig), (ol, og) = inputs, outputs

        def conv(a: int, b: int) -> nn.Module | None:
            if not a or not b:
                return None
            return nn.Conv2d(a, b, kernel, stride, pad, bias=False, padding_mode="reflect" if pad else "zeros")

        self.convl2l, self.convl2g, self.convg2l = conv(il, ol), conv(il, og), conv(ig, ol)
        self.convg2g = SpectralTransform(ig, og) if ig and og else None

    def forward(self, x):
        local, wide = x
        out_l = self.convl2l(local)
        if self.convg2l is not None:
            out_l = out_l + self.convg2l(wide)
        if self.convl2g is None:
            return out_l, None
        out_g = self.convl2g(local)
        if self.convg2g is not None:
            out_g = out_g + self.convg2g(wide)
        return out_l, out_g


class FFCBlock(nn.Module):
    def __init__(self, inputs: tuple[int, int], outputs: tuple[int, int], kernel: int = 3, stride: int = 1,
                 pad: int = 1) -> None:
        super().__init__()
        self.ffc = FFC(inputs, outputs, kernel, stride, pad)
        self.bn_l = nn.BatchNorm2d(outputs[0])
        self.bn_g = nn.BatchNorm2d(outputs[1]) if outputs[1] else None

    def forward(self, x):
        local, wide = self.ffc(x)
        return F.relu(self.bn_l(local)), F.relu(self.bn_g(wide)) if self.bn_g is not None else None


class ResBlock(nn.Module):
    def __init__(self, dims: tuple[int, int]) -> None:
        super().__init__()
        self.conv1, self.conv2 = FFCBlock(dims, dims), FFCBlock(dims, dims)

    def forward(self, x):
        y = self.conv2(self.conv1(x))
        return x[0] + y[0], x[1] + y[1]


class _Concat(nn.Module):
    def forward(self, x):
        return torch.cat(x, 1)


class _Split(nn.Module):
    def forward(self, x):
        return x, None


class LamaGenerator(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        mixed = (128, 384)
        self.model = nn.Sequential(
            nn.Sequential(nn.ReflectionPad2d(3), _Split()),
            FFCBlock((4, 0), (64, 0), kernel=7, pad=0),
            FFCBlock((64, 0), (128, 0), stride=2),
            FFCBlock((128, 0), (256, 0), stride=2),
            FFCBlock((256, 0), mixed, stride=2),
            *(ResBlock(mixed) for _ in range(18)),
            _Concat(),
            *(m for a in (512, 256, 128) for m in (
                nn.ConvTranspose2d(a, a // 2, 3, stride=2, padding=1, output_padding=1),
                nn.BatchNorm2d(a // 2), nn.ReLU())),
            nn.ReflectionPad2d(3),
            nn.Conv2d(64, 3, 7),
            nn.Sigmoid(),
        )

    def forward(self, image, mask):
        """``image`` in 0..1 and ``mask`` 1 where content is missing, both with sides divisible by 8."""
        filled = self.model(torch.cat([image * (1 - mask), mask], 1))
        return mask * filled + (1 - mask) * image


def load_generator(path) -> LamaGenerator:
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", FutureWarning)
        script = torch.jit.load(str(path), map_location="cpu")
    state = {k.removeprefix("generator."): v for k, v in script.state_dict().items() if k.startswith("generator.")}
    net = LamaGenerator()
    net.load_state_dict(state)
    return net.eval()
