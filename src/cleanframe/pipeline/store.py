"""Reconstructed pixels on disk.

Reconstruction and export are separate steps joined by this store. That is what lets a stopped job resume, a
preview play in the viewer, and a finished job be exported again in another format without running the model again.
Only pixels under the mask are kept, so size follows the area removed, not the video resolution.
"""

from __future__ import annotations

import json
import shutil
import struct
import time
import zlib
from pathlib import Path

import numpy as np

from .plan import Rect


class ResultStore:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._where: dict[tuple[int, int], tuple[Path, int, int]] = {}
        self._seen: set[str] = set()
        self.refresh()

    def refresh(self) -> None:
        """Pick up chunks another process has finished since the last look."""
        for path in sorted(self.folder.glob("r*.chunk")) if self.folder.is_dir() else []:
            if path.name in self._seen:
                continue
            with path.open("rb") as f:
                (size,) = struct.unpack("<I", f.read(4))
                head = json.loads(f.read(size))
            at = 4 + size
            for frame, length in zip(head["frames"], head["lengths"], strict=True):
                self._where[head["region"], frame] = path, at, length
                at += length
            self._seen.add(path.name)

    def write(self, region: int, frames: list[int], pixels: list[np.ndarray]) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        blobs = [zlib.compress(np.ascontiguousarray(p).tobytes(), 1) for p in pixels]
        head = json.dumps({"region": region, "frames": frames, "lengths": [len(b) for b in blobs]}).encode()
        path = self.folder / f"r{region:02d}_{frames[0]:08d}.chunk"
        partial = path.with_suffix(".part")
        with partial.open("wb") as f:
            f.write(struct.pack("<I", len(head)) + head)
            for b in blobs:
                f.write(b)
        partial.replace(path)
        self.refresh()

    def has(self, region: int, frame: int) -> bool:
        return (region, frame) in self._where

    def read(self, region: int, frame: int) -> np.ndarray | None:
        where = self._where.get((region, frame))
        if where is None:
            return None
        path, at, length = where
        with path.open("rb") as f:
            f.seek(at)
            return np.frombuffer(zlib.decompress(f.read(length)), np.uint8).reshape(-1, 3)

    # -- what the job decided, so a resumed job makes the same choices
    def save_meta(self, meta: dict) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        partial = self.folder / "meta.part"
        partial.write_text(json.dumps({**meta, "saved": time.time()}), "utf-8")
        partial.replace(self.folder / "meta.json")

    def meta(self) -> dict | None:
        try:
            return json.loads((self.folder / "meta.json").read_text("utf-8"))
        except (OSError, ValueError):
            return None

    def rects(self) -> list[Rect]:
        return [Rect(*r) for r in (self.meta() or {}).get("rects", [])]

    def size(self) -> int:
        return sum(p.stat().st_size for p in self.folder.glob("*")) if self.folder.is_dir() else 0


def prune(root: Path, days: float = 14, limit: int = 20 << 30) -> None:
    """Delete results not used for ``days``, then the oldest ones until the rest fit in ``limit`` bytes."""
    stores = []
    for folder in root.iterdir():
        if len(folder.name) == 20 and folder.is_dir():  # Only folders that ``store_for`` named.
            files = [f.stat() for f in folder.rglob("*") if f.is_file()]
            stores.append((max((f.st_mtime for f in files), default=0), sum(f.st_size for f in files), folder))
    total = 0
    for used, size, folder in sorted(stores, reverse=True, key=lambda s: s[0]):
        total += size
        if total > limit or used < time.time() - days * 86400:
            shutil.rmtree(folder, ignore_errors=True)
