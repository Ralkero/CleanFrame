"""Where exports go: names from a pattern, and what is wrong with a place before hours of work end there. No Qt."""

from __future__ import annotations

import os
import re
import shutil
import tempfile
import time
from collections.abc import Iterable
from pathlib import Path

from .words import clock

USUAL = "{name} - cleaned{range}"
FIELDS = {"name": "Name of the video", "project": "Name of the project",
          "range": "The range, if only a part is exported", "date": "Date", "time": "Time of day",
          "height": "Height of the picture", "codec": "Video codec",
          "quality": "Quality"}
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"{x}{n}" for x in ("COM", "LPT") for n in range(1, 10))}


def clean(name: str) -> str:
    """Without anything that Windows or Linux do not allow in the name of a file."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", name).strip().rstrip(". ")
    if name.split(".")[0].upper() in _RESERVED:
        name = f"_{name}"
    return name.encode("utf-8")[:200].decode("utf-8", "ignore").rstrip(". ") or "Video"


def wrong(pattern: str) -> str:
    """What is wrong with a pattern for names. Empty if nothing is."""
    if not pattern.strip():
        return "A name is needed."
    unknown = [f for f in re.findall(r"\{([^{}]*)\}", pattern) if f not in FIELDS]
    if unknown:
        return f"There is no {{{unknown[0]}}}. Possible are {', '.join(f'{{{f}}}' for f in FIELDS)}."
    if "{" in re.sub(r"\{[^{}]*\}", "", pattern) or "}" in re.sub(r"\{[^{}]*\}", "", pattern):
        return "A bracket is not closed."
    return ""


def fill(pattern: str, **known: str) -> str:
    """The name for a pattern. Fields without a value leave no gap behind."""
    if wrong(pattern):
        pattern = USUAL
    known = {"date": time.strftime("%Y-%m-%d"), "time": time.strftime("%H-%M"), **known}
    text = re.sub(r"\{([^{}]*)\}", lambda m: str(known.get(m[1], "")), pattern)
    return clean(re.sub(r"\s{2,}", " ", text))


def range_name(begin: float, end: float) -> str:
    """For ``{range}``: a time that can be in the name of a file."""
    def short(t: float) -> str:
        ms = round(t * 1000)
        h, m, s = ms // 3600000, ms // 60000 % 60, ms // 1000 % 60
        return (f"{h}h" if h else "") + f"{m:02d}m{s:02d}s" + (f"{ms % 1000:03d}" if ms % 1000 else "")

    return f" {short(begin)}-{short(end)}"


def key(path: Path | str) -> str:
    """The same for two ways to write the same place."""
    return os.path.normcase(os.path.abspath(path))


def free(path: Path, taken: Iterable[Path | str] = ()) -> Path:
    """The path, or the first with a number behind it that nothing has yet."""
    used, n, out = {key(p) for p in taken}, 1, path
    while out.exists() or key(out) in used:
        n += 1
        out = path.with_name(f"{path.stem} ({n}){path.suffix}")
    return out


def place_trouble(target: Path, need: int = 0) -> str:
    """Why nothing can be saved there. Empty if it can."""
    folder = target.parent
    drive = Path(folder.anchor) if folder.anchor else folder
    try:
        if not drive.exists():
            return f"The drive {drive} is not there. Connect it again, or choose another folder."
        if not folder.is_dir():
            return f"The folder {folder} does not exist."
        with tempfile.TemporaryFile(dir=folder):
            pass
        space = shutil.disk_usage(folder).free
    except PermissionError:
        return f"Nothing can be saved in {folder}, because this account may not write there."
    except OSError as exc:
        return f"Nothing can be saved in {folder}. {exc.strerror or exc}"
    if need and space < need:
        return (f"There is too little space on {drive}: about {need / 1e9:.1f} GB is needed and "
                f"{space / 1e9:.1f} GB is free.")
    return ""


def same_file(a: Path | str, b: Path | str) -> bool:
    try:
        return key(a) == key(b) or (Path(a).exists() and Path(b).exists() and os.path.samefile(a, b))
    except OSError:
        return False


def said(begin: float, end: float, frames: int) -> str:
    return f"{clock(begin)} to {clock(end)}, {frames:,} frame{'' if frames == 1 else 's'}"
