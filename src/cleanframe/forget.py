"""Deleting what CleanFrame keeps outside its program folder, when the user asks for it while uninstalling.

Only things with names that CleanFrame gave them are touched. The folders may be shared with a source checkout, and the
user may have chosen folders that contain other files too.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from . import paths

OWN = ("results", "gpu-kernels", "temp", "sessions", "queue", "waveforms", "logs", "updates", "cache", "settings.ini",
       "storage.json", "storage.part", "updates.json", "speeds.json")


def _delete(path: Path) -> None:
    if path.is_symlink() or path.is_junction() or path.is_file():
        path.unlink(missing_ok=True) if not path.is_junction() else path.rmdir()
    elif path.is_dir():
        shutil.rmtree(path, ignore_errors=True)


def _if_empty(folder: Path) -> None:
    try:
        folder.rmdir()
    except OSError:
        pass


def components() -> None:
    """AI engines and models. They can be downloaded again."""
    from .components.runtimes import catalog
    from .models import CATALOG

    root = paths.components_dir()
    if not root.is_dir():
        return
    for model in CATALOG:
        _delete(root / "models" / model)
    known = {r.folder for r in catalog().values()}
    for entry in (root / "runtime").glob("*") if (root / "runtime").is_dir() else ():
        ours = (entry / "about.json").is_file() or (entry / "progress.json").is_file() or entry.name in known
        if ours or entry.name == "active.json" or entry.name.startswith("~") or entry.suffix in (".part", ".whl"):
            _delete(entry)
    for name in ("models", "runtime"):
        _if_empty(root / name)


def data() -> None:
    """Finished results, settings, logs and recovery copies. Projects and videos are the user's own files."""
    home = paths.home()
    chosen = paths._storage().get("results")
    if chosen and Path(chosen).is_dir():
        for entry in Path(chosen).iterdir():
            if entry.name == "projects" or re.fullmatch(r"[0-9a-f]{12,64}", entry.name):
                _delete(entry)
    elsewhere = paths.components_dir()
    for name in OWN:
        _delete(home / name)
    if elsewhere != home and elsewhere.is_dir() and any(elsewhere.glob("runtime/*")):
        paths.set_components_dir(elsewhere)  # They stay, so a later installation should find them.
    _if_empty(home)
