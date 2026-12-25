"""Short checks that the installed parts work together on this computer."""

from __future__ import annotations

import time

import numpy as np

from .errors import Cancelled
from .hardware import describe

FRAMES, HEIGHT, WIDTH = 12, 128, 192


def footage() -> tuple[np.ndarray, np.ndarray]:
    """A gradient that moves sideways, with a bright box to remove."""
    x = np.arange(WIDTH + FRAMES * 2)
    frames = np.stack([np.stack([np.tile(80 + 60 * np.sin((x[f * 2 : f * 2 + WIDTH]) / 9 + c), (HEIGHT, 1))
                                 for c in range(3)], -1) for f in range(FRAMES)]).astype(np.uint8)
    masks = np.zeros((FRAMES, HEIGHT, WIDTH), bool)
    masks[:, 50:70, 60:130] = True
    frames[masks] = 255
    return frames, masks


def _try(backend, device: str) -> dict:
    frames, masks = footage()
    before = time.perf_counter()
    backend.load(device)
    loaded = time.perf_counter()
    memory = 0
    if device == "cuda":
        import torch

        torch.cuda.reset_peak_memory_stats()
    backend.sizing(HEIGHT, WIDTH, 4 << 30)
    out = backend.inpaint(frames, masks, lambda fraction: None)
    done = time.perf_counter()
    if device == "cuda":
        memory = torch.cuda.max_memory_allocated()
    filled = out[masks].astype(float)
    good = np.array_equal(out[~masks], frames[~masks]) and filled.mean() < 200 and filled.std() > 1
    return {"ok": bool(good), "device": device, "load_seconds": round(loaded - before, 2),
            "seconds": round(done - loaded, 2), "gpu_memory_mb": round(memory / 1e6),
            "problem": "" if good else "It ran, but the result was wrong."}


def run(report=lambda stage, fraction: None) -> dict:
    """Try every installed engine on the best device. The result says what really ran, and where."""
    from .backends import BACKENDS, create

    info = describe()
    device = info["devices"][0]
    out = {"gpu": info["gpu"], "torch": info["torch"], "problem": info["problem"], "device": device, "engines": {}}
    names = list(BACKENDS)
    for n, name in enumerate(names):
        backend = create(name)
        use = device if device in backend.devices else "cpu"
        report(f"Testing {backend.name}", n / len(names))
        if reason := backend.unavailable_reason(use):
            out["engines"][name] = {"ok": False, "installed": False, "device": "", "problem": reason}
            continue
        if info["problem"] and name != "opencv":  # Trying again would only say that it failed before.
            out["engines"][name] = {"ok": False, "installed": True, "device": use, "problem": info["problem"]}
            continue
        try:
            out["engines"][name] = {"installed": True, **_try(backend, use)}
        except Cancelled:
            raise
        except Exception as exc:
            out["engines"][name] = {"ok": False, "installed": True, "device": use,
                                    "problem": f"{type(exc).__name__}: {exc}"}
        finally:
            backend.unload()
    report("Testing", 1.0)
    return out
