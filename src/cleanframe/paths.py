"""Where CleanFrame keeps models, finished results, temporary files and logs.

Windows deliberately uses ``~/.cleanframe`` instead of ``%LOCALAPPDATA%``: apps started from a packaged
(MSIX) parent get a private, redirected copy of ``%LOCALAPPDATA%``, which would make installed models
seem to vanish depending on how CleanFrame was launched.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from .errors import CleanFrameError


def home() -> Path:
    override = os.environ.get("CLEANFRAME_HOME")
    if override:
        root = Path(override)
    elif sys.platform == "win32":
        root = Path.home() / ".cleanframe"
    else:
        root = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "cleanframe"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _sub(name: str, variable: str = "") -> Path:
    override = os.environ.get(variable) if variable else None
    path = Path(override) if override else home() / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def models_dir() -> Path:
    return _sub("models")


def logs_dir() -> Path:
    return _sub("logs")


def temp_dir() -> Path:
    """Files that can be deleted at any time without losing finished work."""
    return _sub("temp", "CLEANFRAME_TEMP")


def sessions_dir() -> Path:
    """Automatic copies of open projects, for recovery."""
    return _sub("sessions")


def old_cache_dir() -> Path:
    """Results of version 0.1. Only read to report its size, and only deleted when the user asks."""
    return Path(os.environ.get("CLEANFRAME_CACHE") or home() / "cache")


def results_dir() -> Path:
    """Finished reconstructions. Nothing in here is ever deleted automatically."""
    if os.environ.get("CLEANFRAME_RESULTS"):
        return _sub("results", "CLEANFRAME_RESULTS")
    try:
        chosen = json.loads((home() / "storage.json").read_text("utf-8")).get("results")
    except (OSError, ValueError):
        chosen = None
    if not chosen:
        return _sub("results")
    if not Path(chosen).is_dir():
        # Starting an empty folder elsewhere would look as if all finished work had vanished.
        raise CleanFrameError(f"The folder with your finished results is not available: {chosen}",
                              "Reconnect that drive, or choose another folder under More, Storage.")
    return Path(chosen)


def set_results_dir(path: Path | None) -> None:
    partial = home() / "storage.part"
    partial.write_text(json.dumps({"results": str(path) if path else None}), "utf-8")
    partial.replace(home() / "storage.json")
