"""What this computer can do, and settings the GPU libraries need before they start."""

from __future__ import annotations

import ctypes
import os
import platform
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

import psutil

from . import paths

VENDORS = {0x1002: "AMD", 0x10DE: "NVIDIA", 0x8086: "Intel"}
# Architectures by product, from AMD's table in github.com/ROCm/TheRock (RELEASES.md). Only used to recommend an engine;
# whether it works is found out by running it.
ARCHITECTURES = (
    (r"RX 9070|R9700|R9600D", "gfx1201", "RDNA 4"), (r"RX 9060", "gfx1200", "RDNA 4"),
    (r"RX 79\d\d|W7[89]00", "gfx1100", "RDNA 3"), (r"RX 7[78]\d\d|W7700", "gfx1101", "RDNA 3"),
    (r"RX 7[3-6]\d\d|W7[56]00", "gfx1102", "RDNA 3"), (r"RX 6[89]\d\d", "gfx1030", "RDNA 2"),
    (r"RX 67\d\d", "gfx1031", "RDNA 2"), (r"RX 66\d\d", "gfx1032", "RDNA 2"),
    (r"RX 57\d\d", "gfx1010", "RDNA 1"),
)
DEVICES = {(0x1002, 0x7550): "gfx1201", (0x1002, 0x7551): "gfx1201"}  # Where the name says too little.


@dataclass(frozen=True)
class Gpu:
    name: str
    vendor: str
    memory: int = 0  # Dedicated, in bytes. 0 if unknown.
    driver: str = ""
    architecture: str = ""  # Such as gfx1201. Empty if unknown or not AMD.
    generation: str = ""


def _architecture(name: str, vendor: int, device: int) -> tuple[str, str]:
    if vendor != 0x1002:
        return "", ""
    known = DEVICES.get((vendor, device), "")
    for pattern, arch, generation in ARCHITECTURES:
        if arch == known or (not known and re.search(pattern, name)):
            return arch, generation
    return known, ""


def graphics_cards() -> list[Gpu]:
    """The graphics cards Windows uses now, without loading any GPU library. The one with most memory first."""
    if sys.platform != "win32":
        return []
    import winreg

    class Device(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_uint32), ("name", ctypes.c_wchar * 32), ("text", ctypes.c_wchar * 128),
                    ("flags", ctypes.c_uint32), ("id", ctypes.c_wchar * 128), ("key", ctypes.c_wchar * 128)]

    found, seen, n = [], set(), 0
    while True:
        device = Device(cb=ctypes.sizeof(Device))
        if not ctypes.windll.user32.EnumDisplayDevicesW(None, n, ctypes.byref(device), 0):
            break
        n += 1
        ids = re.search(r"VEN_([0-9A-F]{4})&DEV_([0-9A-F]{4})", device.id, re.IGNORECASE)
        if not ids or device.id in seen:
            continue
        seen.add(device.id)
        vendor, number = int(ids[1], 16), int(ids[2], 16)
        memory, driver = 0, ""
        try:
            path = re.sub(r"^\\Registry\\Machine\\", "", device.key, flags=re.IGNORECASE)
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
                driver = _value(winreg, key, "RadeonSoftwareVersion") or _value(winreg, key, "DriverVersion") or ""
                memory = _value(winreg, key, "HardwareInformation.qwMemorySize") or 0
        except OSError:
            pass
        memory = int.from_bytes(memory, "little") if isinstance(memory, bytes) else int(memory)
        found.append(Gpu(device.text, VENDORS.get(vendor, "unknown"), memory, str(driver),
                         *_architecture(device.text, vendor, number)))
    return sorted(found, key=lambda g: -g.memory)


def _value(winreg, key, name: str):
    try:
        return winreg.QueryValueEx(key, name)[0]
    except OSError:
        return None


def processor_name() -> str:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            return str(_value(winreg, key, "ProcessorNameString") or platform.processor()).strip()
    except (ImportError, OSError):
        return platform.processor()


def windows_name() -> str:
    if sys.platform != "win32":
        return f"{platform.system()} {platform.release()}"
    build = sys.getwindowsversion().build
    return f"Windows {'11' if build >= 22000 else '10'} (build {build}), {platform.machine()}"


@dataclass(frozen=True)
class Computer:
    system: str
    processor: str
    memory: int
    cards: tuple[Gpu, ...]
    disk_free: int


def inspect(folder: Path | None = None) -> Computer:
    """What the setup shows. Quick, and does not need PyTorch."""
    folder = folder or paths.components_dir()
    while not folder.is_dir() and folder != folder.parent:
        folder = folder.parent
    free = shutil.disk_usage(folder).free if folder.is_dir() else 0
    return Computer(windows_name(), processor_name(), psutil.virtual_memory().total, tuple(graphics_cards()), free)


@dataclass(frozen=True)
class Advice:
    runtime: str  # Id of the recommended engine.
    supported: bool  # The graphics card is one that CleanFrame was made and tested for.
    title: str
    text: str


def advise(computer: Computer) -> Advice:
    """Which AI engine fits this computer. Never claims that something works, only that it should."""
    from .components.runtimes import for_target

    for card in computer.cards:
        if card.architecture and (runtime := for_target(card.architecture)):
            return Advice(runtime.id, True, f"{card.name} can speed up CleanFrame",
                          "CleanFrame was made and tested for this type of card. Setup installs what it needs and then "
                          "checks that it really works. Your graphics driver is not changed.")
    slow = "The AI models can run on the processor instead, which works everywhere but is slow. The Fast setting " \
           "needs no AI."
    if not computer.cards:
        return Advice("cpu", False, "No graphics card with its own driver was found",
                      f"If this computer has one, install its driver from the maker's website first. {slow}")
    card = computer.cards[0]
    if card.vendor == "AMD":
        kind = f" ({card.generation}, {card.architecture})" if card.architecture else ""
        reason = f"So far, acceleration has only been tested on Radeon RX 9070 cards, not on this type{kind}."
    else:
        reason = f"So far, acceleration only works on Radeon RX 9070 cards, not on {card.vendor} graphics."
    return Advice("cpu", False, f"{card.name} cannot be used for acceleration yet", f"{reason} {slow}")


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
    if paths.frozen():  # Else up to 1 GB would stay in the user's profile after removing CleanFrame.
        os.environ.setdefault("AMD_COMGR_CACHE_DIR", str(root / "comgr"))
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
        "system": windows_name(),
        "cpu": processor_name(),
        "ram_gb": round(psutil.virtual_memory().total / 2**30, 1),
        "torch": "",
        "problem": "",  # Why PyTorch is there but does not work.
        "gpu": "",
        "devices": ["cpu"],
    }
    try:
        import torch
    except ImportError as exc:
        if exc.name != "torch":
            info["problem"] = f"{type(exc).__name__}: {exc}"
        return info
    except Exception as exc:  # A missing or damaged library.
        info["problem"] = f"{type(exc).__name__}: {exc}"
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
