"""Where CleanFrame keeps models, finished results, temporary files and logs.

The installed app and a source checkout share one data folder in the user's profile. The portable app keeps its data
next to ``CleanFrame.exe``, see ``portable``. Program folders are never written to otherwise.

Windows deliberately uses ``~/.cleanframe`` instead of ``%LOCALAPPDATA%``: apps started from a packaged
(MSIX) parent get a private, redirected copy of ``%LOCALAPPDATA%``, which would make installed models
seem to vanish depending on how CleanFrame was launched.
"""

from __future__ import annotations

import functools
import json
import os
import sys
import tempfile
from pathlib import Path

from .errors import CleanFrameError


def frozen() -> bool:
    """Running as the packaged Windows app rather than from source."""
    return bool(getattr(sys, "frozen", False))


def app_dir() -> Path:
    """The folder with ``CleanFrame.exe``, or the package when running from source."""
    return Path(sys.executable).parent if frozen() else Path(__file__).parent


def shared_home() -> Path:
    """The data folder of installed copies and source checkouts."""
    if sys.platform == "win32":
        return Path.home() / ".cleanframe"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "cleanframe"


PORTABLE = "portable.json"


def portable() -> dict | None:
    """The settings of a portable copy, or None. ``data`` is its data folder, relative to the app, so that the whole
    folder can be moved. An empty ``data`` means: use the shared folder of an installed CleanFrame instead."""
    if not frozen():
        return None
    try:
        found = json.loads((app_dir() / PORTABLE).read_text("utf-8"))
        return found if isinstance(found, dict) else {}
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {}


def set_portable_data(own: bool) -> None:
    """Choose between data next to the app and the shared folder. Takes effect at the next start."""
    file = app_dir() / PORTABLE
    file.with_suffix(".part").write_text(json.dumps({"data": "Data" if own else ""}), "utf-8")
    file.with_suffix(".part").replace(file)


def writable(folder: Path) -> bool:
    """Tried, because permissions on Windows cannot be told from their description."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=folder):
            return True
    except OSError:
        return False


@functools.cache
def _portable_home(app: Path, data: str) -> Path | None:
    folder = app / data
    return folder if writable(folder) else None  # On a read-only disk the shared folder has to do.


def home() -> Path:
    override = os.environ.get("CLEANFRAME_HOME")
    if override:
        root = Path(override)
    else:
        choice = portable()
        data = choice.get("data", "Data") if choice is not None else ""
        root = (_portable_home(app_dir(), data) if data else None) or shared_home()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _sub(name: str, variable: str = "") -> Path:
    override = os.environ.get(variable) if variable else None
    path = Path(override) if override else home() / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def _storage() -> dict:
    try:
        found = json.loads((home() / "storage.json").read_text("utf-8"))
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def _set_storage(key: str, path: Path | None) -> None:
    partial = home() / "storage.part"
    partial.write_text(json.dumps({**_storage(), key: str(path) if path else None}), "utf-8")
    partial.replace(home() / "storage.json")


def components_dir() -> Path:
    """The folder with ``models`` and ``runtime``, several GB. It may be on a drive that is missing right now, in which
    case nothing counts as installed."""
    chosen = _storage().get("components")
    return Path(chosen) if chosen else home()


def set_components_dir(path: Path | None) -> None:
    _set_storage("components", None if path is None or path == home() else path)


def models_dir() -> Path:
    """Only exists once something is installed, like the next one."""
    return components_dir() / "models"


def runtime_dir() -> Path:
    return components_dir() / "runtime"


def updates_dir() -> Path:
    return _sub("updates")


def logs_dir() -> Path:
    return _sub("logs")


def temp_dir() -> Path:
    """Files that can be deleted at any time without losing finished work."""
    return _sub("temp", "CLEANFRAME_TEMP")


def sessions_dir() -> Path:
    """Automatic copies of open projects, for recovery."""
    return _sub("sessions")


def queue_dir() -> Path:
    """The jobs of the queue, with their copies of projects."""
    return _sub("queue")


def queue_place() -> Path:
    """Where that is, without making it. It may be impossible to make."""
    return home() / "queue"


def speeds_file() -> Path:
    """How fast this computer was, for estimates."""
    return home() / "speeds.json"


def old_cache_dir() -> Path:
    """Results of version 0.1. Only read to report its size, and only deleted when the user asks."""
    return Path(os.environ.get("CLEANFRAME_CACHE") or home() / "cache")


def results_dir() -> Path:
    """Finished reconstructions. Nothing in here is ever deleted automatically."""
    if os.environ.get("CLEANFRAME_RESULTS"):
        return _sub("results", "CLEANFRAME_RESULTS")
    chosen = _storage().get("results")
    if not chosen:
        return _sub("results")
    if not Path(chosen).is_dir():
        # Starting an empty folder elsewhere would look as if all finished work had vanished.
        raise CleanFrameError(f"The folder with your finished results is not available: {chosen}",
                              "Reconnect that drive, or choose another folder under More, Storage.")
    return Path(chosen)


def set_results_dir(path: Path | None) -> None:
    _set_storage("results", path)
