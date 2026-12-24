"""Where CleanFrame keeps models, caches and logs.

Windows deliberately uses ``~/.cleanframe`` instead of ``%LOCALAPPDATA%``: apps started from a packaged
(MSIX) parent get a private, redirected copy of ``%LOCALAPPDATA%``, which would make installed models
seem to vanish depending on how CleanFrame was launched.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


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


def _sub(name: str) -> Path:
    path = home() / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def models_dir() -> Path:
    return _sub("models")


def cache_dir() -> Path:
    override = os.environ.get("CLEANFRAME_CACHE")
    if override:
        path = Path(override)
        path.mkdir(parents=True, exist_ok=True)
        return path
    return _sub("cache")


def logs_dir() -> Path:
    return _sub("logs")
