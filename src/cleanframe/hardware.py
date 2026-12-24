"""What this computer can do, and settings the GPU libraries need before they start."""

from __future__ import annotations

import ctypes
import os
import platform
import sys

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


def gpu_memory_of_others() -> int:
    """Dedicated GPU memory other programs hold, from the counters Task Manager uses. A typical value if unknown."""
    typical = 5 << 29
    try:
        used = _counter(r"\GPU Adapter Memory(*)\Dedicated Usage")
        ours = _counter(rf"\GPU Process Memory(pid_{os.getpid()}_*)\Dedicated Usage")
    except OSError:
        return typical
    return max(0, int(max(used) - sum(ours))) if used else typical


def _counter(path: str) -> list[float]:
    """Current values of a Windows performance counter, one per matching instance."""
    pdh = ctypes.WinDLL("pdh")

    class Item(ctypes.Structure):
        _fields_ = [("name", ctypes.c_wchar_p), ("status", ctypes.c_uint32), ("value", ctypes.c_double)]

    query, counter = ctypes.c_void_p(), ctypes.c_void_p()
    if pdh.PdhOpenQueryW(None, None, ctypes.byref(query)):
        raise OSError("performance counters are unavailable")
    try:
        if pdh.PdhAddEnglishCounterW(query, path, None, ctypes.byref(counter)) or pdh.PdhCollectQueryData(query):
            return []  # No instance matches: this process has not used the GPU yet.
        size, count, as_double = ctypes.c_uint32(0), ctypes.c_uint32(0), 0x200
        read = pdh.PdhGetFormattedCounterArrayW
        read(counter, as_double, ctypes.byref(size), ctypes.byref(count), None)
        buffer = ctypes.create_string_buffer(max(size.value, 1))
        if read(counter, as_double, ctypes.byref(size), ctypes.byref(count), buffer):
            return []
        return [i.value for i in ctypes.cast(buffer, ctypes.POINTER(Item))[: count.value]]
    finally:
        pdh.PdhCloseQuery(query)


def memory_budget(device: str, vram_limit_gb: float | None = None, ram_limit_gb: float | None = None) -> int:
    """Bytes a model may use now, within any limit the user set. On the GPU the limit is also enforced.

    Windows does not fail when GPU memory runs out: it quietly moves some to system memory, which measured 3 to 8 times
    slower. PyTorch cannot see this coming, because it reports memory used by other programs as free. So count what
    they use, leave room for the driver, and have PyTorch refuse anything beyond that.
    """
    if device == "cuda":
        import torch

        free, total = torch.cuda.mem_get_info()
        ours = torch.cuda.memory_reserved()
        if sys.platform == "win32":
            ceiling = total - gpu_memory_of_others() - (4 << 30)
        else:
            ceiling = free + ours - (3 << 29)
        if vram_limit_gb:
            ceiling = min(ceiling, int(vram_limit_gb * (1 << 30)))
        ceiling = min(max(ceiling, 2 << 30), total)
        torch.cuda.set_per_process_memory_fraction(ceiling / total)
        return ceiling - torch.cuda.memory_allocated()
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
