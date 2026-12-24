"""What this computer can do, and settings the GPU libraries need before they start."""

from __future__ import annotations

import os
import platform

import psutil

from . import paths


def prepare_gpu_environment() -> None:
    """Keep compiled GPU kernels between runs. Must run before torch is imported.

    ROCm compiles kernels for each new picture size. Without a file to store them, rocFFT repeats several seconds
    of compilation in every process.
    """
    root = paths.home() / "gpu-kernels"
    root.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("ROCFFT_RTC_CACHE_PATH", str(root / "rocfft.db"))
    os.environ.setdefault("MIOPEN_CUSTOM_CACHE_DIR", str(root / "miopen"))
    os.environ.setdefault("MIOPEN_USER_DB_PATH", str(root / "miopen-db"))
    os.environ.setdefault("MIOPEN_LOG_LEVEL", "3")  # Errors only; it warns about missing tuning files on RDNA4.


def memory_budget(device: str, vram_limit_gb: float | None = None, ram_limit_gb: float | None = None) -> int:
    """Bytes a model may use now: what is free, minus room for the desktop, within any limit the user set."""
    if device == "cuda":
        import torch

        free, _ = torch.cuda.mem_get_info()
        free += torch.cuda.memory_reserved() - torch.cuda.memory_allocated()  # Ours to reuse.
        budget = free - (1 << 30)
        limit = vram_limit_gb
    else:
        budget = int(psutil.virtual_memory().available * 0.5)
        limit = ram_limit_gb
    if limit:
        budget = min(budget, int(limit * (1 << 30)))
    return max(budget, 1 << 30)


def describe() -> dict:
    """A summary for the UI and bug reports. Imports torch, so call it in the worker."""
    info = {
        "system": f"{platform.system()} {platform.release()}",
        "cpu": platform.processor(),
        "ram_gb": round(psutil.virtual_memory().total / 2**30, 1),
        "torch": "",
        "gpu": "",
        "devices": ["cpu"],
    }
    try:
        import torch
    except ImportError:
        return info
    info["torch"] = torch.__version__
    if torch.cuda.is_available():
        props = torch.cuda.get_device_properties(0)
        info["gpu"] = props.name
        info["gpu_arch"] = getattr(props, "gcnArchName", "")
        info["vram_gb"] = round(props.total_memory / 2**30, 1)
        info["compute"] = f"ROCm {torch.version.hip}" if torch.version.hip else f"CUDA {torch.version.cuda}"
        info["devices"] = ["cuda", "cpu"]
    return info
