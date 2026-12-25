"""Downloading, checking and removing models."""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import zipfile
from collections.abc import Callable
from pathlib import Path

from .. import paths
from ..components import downloads
from ..errors import CleanFrameError
from .catalog import CATALOG, ModelSpec, SourceArchive

Progress = Callable[[str, int, int], None]  # What, bytes done, bytes in total.


def folder(model_id: str) -> Path:
    return paths.models_dir() / model_id


def installed(model_id: str) -> bool:
    """True when every file is present at the right size and was verified at install time."""
    spec, root = CATALOG[model_id], folder(model_id)
    marker = root / "installed.json"
    if not marker.is_file():
        return False
    try:
        if json.loads(marker.read_text("utf-8")) != _marker(spec):
            return False
    except ValueError:
        return False
    if any(not (p := root / f.name).is_file() or p.stat().st_size != f.size for f in spec.files):
        return False
    return spec.source is None or all((root / spec.source.folder / m).is_file() for m in spec.source.members)


def _marker(spec: ModelSpec) -> dict:
    return {"files": {f.name: f.sha256 for f in spec.files}, "source": spec.source.sha256 if spec.source else None}


def _source_hash(root: Path, source: SourceArchive) -> str:
    digest = hashlib.sha256()
    for name in sorted(source.members):
        data = (root / name).read_bytes().replace(b"\r\n", b"\n")
        digest.update(name.encode() + b"\0" + data + b"\0")
    return digest.hexdigest()


def verify(model_id: str) -> bool:
    """Re-hash everything on disk."""
    spec, root = CATALOG[model_id], folder(model_id)
    try:
        good = all(downloads.file_hash(root / f.name) == f.sha256 for f in spec.files)
        if spec.source:
            good = good and _source_hash(root / spec.source.folder, spec.source) == spec.source.sha256
        return good
    except OSError:
        return False


def remove(model_id: str) -> None:
    shutil.rmtree(folder(CATALOG[model_id].id), ignore_errors=True)


def _fetch_source(source: SourceArchive, root: Path) -> None:
    with downloads.open_url(source.url) as response:
        archive = zipfile.ZipFile(io.BytesIO(response.read()))
    staging = root / (source.folder + ".part")
    shutil.rmtree(staging, ignore_errors=True)
    for name in source.members:  # A fixed list, so nothing in the archive can choose where it lands.
        target = staging / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(archive.read(source.prefix + name))
    if _source_hash(staging, source) != source.sha256:
        shutil.rmtree(staging, ignore_errors=True)
        raise CleanFrameError("The downloaded model code differs from the version CleanFrame reviewed, "
                              "so it was not installed.")
    final = root / source.folder
    shutil.rmtree(final, ignore_errors=True)
    staging.rename(final)


def install(model_id: str, progress: Progress = lambda what, done, total: None) -> None:
    """Download and verify, continuing an earlier attempt. ``progress`` may raise ``Cancelled`` to stop."""
    spec, root = CATALOG[model_id], folder(model_id)
    if not paths.components_dir().is_dir():
        raise CleanFrameError(f"The folder for AI components is not available: {paths.components_dir()}",
                              "Reconnect that drive, or choose another folder.")
    root.mkdir(parents=True, exist_ok=True)
    downloads.need_space(root, spec.size + (200 << 20), spec.name)
    done = 0

    def tick(n: int) -> None:
        nonlocal done
        done += n
        progress(f"Downloading {spec.name}", min(done, spec.size), spec.size)

    with downloads.disk_errors(root):
        for remote in spec.files:
            downloads.fetch(remote.url, root / remote.name, remote.size, remote.sha256, tick)
        if spec.source:
            try:
                _fetch_source(spec.source, root)
            except downloads.trouble() as exc:
                raise CleanFrameError(f"{spec.name} could not be downloaded.", "Check your internet connection and try "
                                      f"again. It continues where it stopped.\n\nDetails: {exc}") from exc
        (root / "installed.json").write_text(json.dumps(_marker(spec), indent=1), "utf-8")
