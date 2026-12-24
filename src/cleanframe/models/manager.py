"""Downloading, checking and removing models."""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable
from pathlib import Path

from .. import paths
from ..errors import CleanFrameError
from .catalog import CATALOG, ModelSpec, RemoteFile, SourceArchive

Progress = Callable[[float], None]
_CHUNK = 1 << 20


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


def _file_hash(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def verify(model_id: str) -> bool:
    """Re-hash everything on disk."""
    spec, root = CATALOG[model_id], folder(model_id)
    try:
        good = all(_file_hash(root / f.name) == f.sha256 for f in spec.files)
        if spec.source:
            good = good and _source_hash(root / spec.source.folder, spec.source) == spec.source.sha256
        return good
    except OSError:
        return False


def remove(model_id: str) -> None:
    shutil.rmtree(folder(CATALOG[model_id].id), ignore_errors=True)


def _open(url: str):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "CleanFrame"}), timeout=30)


def _download(remote: RemoteFile, target: Path, tick: Callable[[int], None]) -> None:
    if target.is_file() and target.stat().st_size == remote.size and _file_hash(target) == remote.sha256:
        tick(remote.size)
        return
    partial = target.with_name(target.name + ".part")
    digest = hashlib.sha256()
    with _open(remote.url) as response, partial.open("wb") as out:
        while block := response.read(_CHUNK):
            out.write(block)
            digest.update(block)
            tick(len(block))
    if digest.hexdigest() != remote.sha256:
        partial.unlink(missing_ok=True)
        raise CleanFrameError(f"The download of {remote.name} did not match its expected checksum and was deleted.",
                              "Try again. If it keeps happening the upstream file has changed.")
    partial.replace(target)


def _fetch_source(source: SourceArchive, root: Path) -> None:
    with _open(source.url) as response:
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


def install(model_id: str, progress: Progress = lambda f: None) -> None:
    """Download and verify. ``progress`` may raise ``Cancelled`` to stop."""
    spec, root = CATALOG[model_id], folder(model_id)
    root.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(root).free < spec.size + (200 << 20):
        raise CleanFrameError(f"There is not enough free disk space for {spec.name}.",
                              f"It needs about {spec.size / 1e6:.0f} MB in {root}.")
    done = 0

    def tick(n: int) -> None:
        nonlocal done
        done += n
        progress(min(1.0, done / spec.size))

    try:
        for remote in spec.files:
            _download(remote, root / remote.name, tick)
        if spec.source:
            _fetch_source(spec.source, root)
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        raise CleanFrameError(f"{spec.name} could not be downloaded.",
                              f"Check your internet connection and try again.\n\nDetails: {exc}") from exc
    (root / "installed.json").write_text(json.dumps(_marker(spec), indent=1), "utf-8")
