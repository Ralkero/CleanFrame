"""Finished reconstructions on disk. Nothing here is ever deleted without the user asking for it.

    results/
      <video fingerprint>/
        source.json, scenes-2.npy
        <recipe>/                   one crop of one area with one set of settings, see ``resolve.recipe``
          recipe.json               what the recipe is, and the window length and scale chosen for it
          <start>-<stop>-<first>-<last>-<neighbours>-<size>.run
      projects/<project id>.json    which recipes each project has used

A ``.run`` file holds what an engine made of one run of frames. It is written under another name, flushed, and renamed,
so a file that has its final name is complete. Its size is part of the name and every frame has a checksum, so a
damaged file is recognised. There is no separate "finished" flag that could disagree with the files.

Because the folder is named after everything that affects the pixels, a change of paint or settings leads to another
folder and undoing the change leads back to the first.
"""

from __future__ import annotations

import contextlib
import errno
import json
import logging
import os
import shutil
import struct
import time
import zlib
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .. import paths
from ..errors import CleanFrameError
from .plan import Window

log = logging.getLogger(__name__)

MAGIC = b"CFR2"
FORMAT = 2
RESERVE = 1 << 30  # Never fill a disk completely.


class Damaged(Exception):
    """A result file that is missing or does not hold what it should."""


class DiskFull(CleanFrameError):
    def __init__(self, folder: Path, free: int) -> None:
        super().__init__(f"The disk is nearly full ({free / 1e9:.1f} GB free), so work was stopped.",
                         "Everything finished so far is kept. Free some space, or move or clear results under More, "
                         f"Storage, then start again to continue.\n\nResults are kept in {folder}.")


@dataclass(frozen=True)
class Entry:
    """One ``.run`` file, described by its name."""

    path: Path
    window: Window
    first: int  # Frames first..last hold pixels; the others were context.
    last: int
    neighbours: str  # Tag of the other areas that were masked nearby.
    size: int
    stood_in: int = 0  # How many frames the engine was given another picture for. The head says which.


def named(path: Path) -> Entry:
    """What the name of a ``.run`` file says. ``ValueError`` if it is not one."""
    start, stop, first, last, neighbours, size, *more = path.name[:-4].split("-")
    if len(more) > 1 or (more and not (more[0][:1] == "s" and more[0][1:].isdigit())):
        raise ValueError(path.name)
    return Entry(path, Window(int(start), int(stop)), int(first), int(last), neighbours, int(size),
                 int(more[0][1:]) if more else 0)


def replace_file(source: Path, target: Path) -> None:
    """Rename, waiting out a virus scanner or a reader that has the target open for a moment."""
    for attempt in range(20):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.05)


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(f"{path.name}.{os.getpid()}.part")
    partial.write_text(json.dumps(data, indent=1), "utf-8")
    replace_file(partial, path)


def read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text("utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def check_space(folder: Path, need: int = 0) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(folder).free
    if free < need + RESERVE:
        raise DiskFull(folder, free)


# What results say about themselves, for every ``RunStore`` of this process: deciding which results may be used
# reads it for many of them, again after every change to the project. A result is found again by its name, its date
# and its size, so one that was made anew is read anew.
_HEADS: dict[Path, tuple[tuple[int, int], tuple[dict, int]]] = {}
_HEADS_MOST = 20000


class RunStore:
    """The runs of one recipe."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._heads: dict[Path, tuple[dict, int]] = {}

    # -- recipe
    def recipe(self) -> dict | None:
        """None if absent or unreadable. The runs then have to be made again, because their grid is not known."""
        data = read_json(self.folder / "recipe.json")
        return data if data and data.get("format") == FORMAT and "sizing" in data else None

    def save_recipe(self, data: dict) -> None:
        write_json(self.folder / "recipe.json", {"format": FORMAT, **data})

    # -- runs
    def entries(self) -> tuple[list[Entry], list[Path]]:
        """All complete runs, oldest first, and the files that are cut short."""
        good, bad = [], []
        try:
            listing = list(os.scandir(self.folder))
        except OSError:
            return [], []
        for item in listing:
            if not item.name.endswith(".run"):
                continue
            try:
                entry = named(Path(item.path))
                stat = item.stat()
            except (ValueError, OSError):
                continue
            (good.append((stat.st_mtime_ns, entry)) if stat.st_size == entry.size else bad.append(entry.path))
        return [e for _, e in sorted(good, key=lambda x: x[0])], bad

    def write(self, window: Window, first: int, pixels: list[np.ndarray], neighbours: str, info: dict) -> Entry:
        last = first + len(pixels)
        blobs = [zlib.compress(np.ascontiguousarray(p).tobytes(), 1) for p in pixels]
        head = json.dumps({"format": FORMAT, "lengths": [len(b) for b in blobs], "sums": [zlib.crc32(b) for b in blobs],
                           "count": len(pixels[0]), **info}).encode()
        size = 12 + len(head) + sum(map(len, blobs))
        # In the name as well, so that such runs can be told apart without opening every file.
        mark = f"-s{len(info['stood_in'])}" if info.get("stood_in") else ""
        name = f"{window.start:08d}-{window.stop:08d}-{first:08d}-{last:08d}-{neighbours}-{size}{mark}.run"
        partial = self.folder / f"{window.start:08d}.{os.getpid()}.part"
        try:
            check_space(self.folder, size)
            with partial.open("wb") as f:
                f.write(MAGIC + struct.pack("<II", len(head), zlib.crc32(head)) + head)
                for b in blobs:
                    f.write(b)
                f.flush()
                os.fsync(f.fileno())
            replace_file(partial, self.folder / name)
        except OSError as exc:
            with contextlib.suppress(OSError):
                partial.unlink()
            if exc.errno == errno.ENOSPC:
                raise DiskFull(self.folder, shutil.disk_usage(self.folder).free) from exc
            raise
        entry = Entry(self.folder / name, window, first, last, neighbours, size, len(info.get("stood_in") or ()))
        # A forced repeat replaces the same run, only now that the new one is safe.
        prefix = f"{window.start:08d}-{window.stop:08d}-{first:08d}-{last:08d}-{neighbours}-"
        for old in self.folder.glob(prefix + "*.run"):
            if old.name != name:
                delete(old)
        self._heads.pop(entry.path, None)
        _HEADS.pop(entry.path, None)
        return entry

    def head(self, entry: Entry) -> dict:
        return self._head(entry)[0]

    def _head(self, entry: Entry) -> tuple[dict, int]:
        if entry.path not in self._heads:
            try:
                made = entry.path.stat()
                stamp = (made.st_mtime_ns, made.st_size)
                if (known := _HEADS.get(entry.path)) and known[0] == stamp:
                    self._heads[entry.path] = known[1]
                    return known[1]
                with entry.path.open("rb") as f:
                    start = f.read(12)
                    length, checksum = struct.unpack("<II", start[4:])
                    raw = f.read(length)
                if start[:4] != MAGIC or zlib.crc32(raw) != checksum:
                    raise Damaged(entry.path)
                self._heads[entry.path] = json.loads(raw), 12 + length
                if len(_HEADS) >= _HEADS_MOST:
                    _HEADS.clear()
                _HEADS[entry.path] = stamp, self._heads[entry.path]
            except (OSError, struct.error, ValueError) as exc:
                raise Damaged(entry.path) from exc
        return self._heads[entry.path]

    def read(self, entry: Entry, frame: int, count: int) -> np.ndarray:
        """The stored pixels of one frame. ``count`` is how many there must be."""
        head, at = self._head(entry)
        k = frame - entry.first
        try:
            with entry.path.open("rb") as f:
                f.seek(at + sum(head["lengths"][:k]))
                blob = f.read(head["lengths"][k])
            if zlib.crc32(blob) != head["sums"][k]:
                raise Damaged(entry.path)
            pixels = np.frombuffer(zlib.decompress(blob), np.uint8)
        except (OSError, IndexError, zlib.error) as exc:
            raise Damaged(entry.path) from exc
        if pixels.size != count * 3:
            raise Damaged(entry.path)
        return pixels.reshape(-1, 3)

    def verify(self, entry: Entry, count: int) -> bool:
        """Read all of it and compare the checksums."""
        try:
            head, _ = self._head(entry)
            data = entry.path.read_bytes()
        except (Damaged, OSError):
            return False
        if head["count"] != count or len(head["lengths"]) != entry.last - entry.first or len(data) != entry.size:
            return False
        at = len(data) - sum(head["lengths"])
        for length, checksum in zip(head["lengths"], head["sums"], strict=True):
            if zlib.crc32(memoryview(data)[at : at + length]) != checksum:
                return False
            at += length
        return True


def set_aside(path: Path) -> None:
    """Take a damaged file out of use. It is kept with the temporary files in case someone wants to look at it."""
    try:
        replace_file(path, path.with_suffix(".damaged"))
        log.warning("Set aside a damaged result: %s", path)
    except FileNotFoundError:
        pass


def delete(path: Path) -> int:
    """Delete one file and return its size, or 0 if it is in use or gone."""
    for attempt in range(10):
        try:
            size = path.stat().st_size
            path.unlink()
            return size
        except FileNotFoundError:
            return 0
        except PermissionError:
            time.sleep(0.05 * (attempt > 0))
    log.warning("Could not delete %s", path)
    return 0


@dataclass(frozen=True)
class Usage:
    project: int
    unused: int  # Part of ``project``: earlier versions that no current area uses.
    total: int
    temporary: int
    old: int  # Results of version 0.1.
    free: int


class Library:
    """All finished results, for all videos and projects."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or paths.results_dir()
        self.projects = self.root / "projects"

    def video(self, fingerprint: str) -> Path:
        return self.root / fingerprint

    def store(self, fingerprint: str, recipe: str) -> RunStore:
        return RunStore(self.root / fingerprint / recipe)

    # -- which project uses what
    def record(self, project_id: str) -> dict:
        data = read_json(self.projects / f"{project_id}.json") or {}
        return {"video": "", "name": "", "areas": {}, **data}

    def save_record(self, project_id: str, record: dict) -> None:
        write_json(self.projects / f"{project_id}.json", record)

    def note_use(self, project_id: str, fingerprint: str, name: str, areas: dict[str, dict]) -> None:
        """Remember that a project uses these recipes. ``areas``: id to ``{"name", "recipes", "look"}``."""
        record = self.record(project_id)
        record.update(video=fingerprint, name=name, used=time.time())
        for area, now in areas.items():
            before = record["areas"].get(area, {}).get("recipes", [])
            record["areas"][area] = {**now, "recipes": [*(r for r in before if r not in now["recipes"]),
                                                        *now["recipes"]]}
        self.save_record(project_id, record)

    def copy_record(self, old: str, new: str) -> None:
        if (self.projects / f"{old}.json").exists():
            self.save_record(new, self.record(old))

    def users(self, fingerprint: str, recipe: str, *, apart_from: str = "") -> list[str]:
        """Names of the other projects that have used a recipe."""
        out = []
        for path in self.projects.glob("*.json"):
            record = read_json(path)
            if path.stem != apart_from and record and record.get("video") == fingerprint and any(
                    recipe in a.get("recipes", []) for a in record.get("areas", {}).values()):
                out.append(record.get("name") or "another project")
        return out

    # -- space
    def size_of(self, folders: Iterable[Path]) -> int:
        return sum(size for f in folders for _, size in files(f))

    def recipes_of(self, project_id: str) -> dict[str, list[str]]:
        """Every recipe folder a project has used, by area."""
        return {a: list(v.get("recipes", [])) for a, v in self.record(project_id)["areas"].items()}

    def leftovers(self) -> Iterator[Path]:
        """Unfinished and damaged files inside the results folder."""
        for path, _ in files(self.root):
            if path.suffix in (".part", ".damaged"):
                yield path

    def usage(self, project_id: str, fingerprint: str, current: set[str]) -> Usage:
        folder = self.video(fingerprint)
        mine = {r for rs in self.recipes_of(project_id).values() for r in rs} | current
        spare = sum(p.stat().st_size for p in self.leftovers() if p.exists())
        return Usage(
            project=self.size_of(folder / r for r in mine),
            unused=self.size_of(folder / r for r in mine - current),
            total=max(0, self.size_of([self.root]) - spare),
            temporary=self.size_of([paths.temp_dir()]) + spare,
            old=self.size_of([paths.old_cache_dir()]),
            free=shutil.disk_usage(self.root).free)

    def remove_recipes(self, fingerprint: str, recipes: Iterable[str], project_id: str, *,
                       dry: bool = False) -> tuple[int, list[str]]:
        """Delete whole recipes, except those another project has used. Returns bytes and who else needs them."""
        freed, kept, gone = 0, [], set()
        for recipe in dict.fromkeys(recipes):
            if others := self.users(fingerprint, recipe, apart_from=project_id):
                kept += others
                continue
            folder = self.video(fingerprint) / recipe
            freed += self.size_of([folder])
            if not dry:
                shutil.rmtree(folder, ignore_errors=True)
                gone.add(recipe)
        if gone:
            record = self.record(project_id)
            for area in record["areas"].values():
                area["recipes"] = [r for r in area.get("recipes", []) if r not in gone]
            self.save_record(project_id, record)
        return freed, sorted(set(kept))


def files(folder: Path) -> Iterator[tuple[Path, int]]:
    try:
        listing = list(os.scandir(folder))
    except OSError:
        return
    for item in listing:
        if item.is_dir(follow_symlinks=False):
            yield from files(Path(item.path))
        else:
            with contextlib.suppress(OSError):
                yield Path(item.path), item.stat().st_size


def clear_temporary(library: Library | None, older_than: float = 0, *, dry: bool = False) -> int:
    """Delete quick checks, unfinished files and damaged ones. Finished results are not touched."""
    freed, limit = 0, time.time() - older_than
    lost = list(library.leftovers()) if library else []
    for path in [*(p for p, _ in files(paths.temp_dir())), *lost]:
        with contextlib.suppress(OSError):
            if not older_than or path.stat().st_mtime <= limit:  # A new file can seem to be from the future.
                freed += path.stat().st_size if dry else delete(path)
    if dry:
        return freed
    for folder, _, _ in sorted(os.walk(paths.temp_dir()), reverse=True):
        if Path(folder) != paths.temp_dir():
            with contextlib.suppress(OSError):
                os.rmdir(folder)  # Only succeeds when empty.
    return freed


def move_library(source: Path, target: Path, report) -> None:
    """Copy every result, compare, switch over, and only then delete the originals."""
    source, target = source.resolve(), target.resolve()
    if target == source or source in target.parents or target in source.parents:
        raise CleanFrameError("Choose a folder outside the current results folder.")
    if target.exists() and any(target.iterdir()):
        raise CleanFrameError("Choose an empty folder.", f"There are already files in {target}.")
    todo = [(p, s) for p, s in files(source) if p.suffix != ".part"]
    total = sum(s for _, s in todo)
    target.mkdir(parents=True, exist_ok=True)
    check_space(target, total)
    done = 0
    try:
        for path, size in todo:
            copy = target / path.relative_to(source)
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, copy)
            if _sum(copy) != _sum(path):
                raise CleanFrameError("A file was not copied correctly, so nothing was changed.", str(path))
            done += size
            report("Moving results", done / max(1, total))
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)
        raise
    paths.set_results_dir(target)
    for path, _ in todo:
        delete(path)
    for folder, _, _ in sorted(os.walk(source), reverse=True):
        with contextlib.suppress(OSError):
            os.rmdir(folder)


def _sum(path: Path) -> int:
    value = 0
    with path.open("rb") as f:
        while block := f.read(1 << 20):
            value = zlib.crc32(block, value)
    return value
