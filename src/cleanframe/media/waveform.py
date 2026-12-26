"""The loudness of a sound track over time, for drawing it. Kept in a file, apart from anything the AI makes.

A *bin* is a short stretch of time with the lowest and highest sample in it. The finest level has up to 400 of them for
each second, every further one covers ``STEP`` times as much, so that drawing never looks at more than a few for each
pixel. Two hours take about 13 MB.
"""

from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path

import numpy as np

from .. import paths
from .probe import MediaInfo
from .sound import SoundReader

log = logging.getLogger(__name__)
VERSION = 1
FINEST = 400  # Bins for each second.
MOST = 3_000_000  # Bins. Longer videos get coarser ones, so memory stays bounded.
STEP = 8
PART = 20.0  # Seconds that are read in one go.
KEEP = 200 << 20  # Bytes for the files of all videos.


class Waveform:
    """``levels[0]`` has the finest bins, as bins by channels by (lowest, highest) from -127 to 127."""

    def __init__(self, duration: float) -> None:
        self.rate = FINEST
        while self.rate > 25 and duration * self.rate > MOST:
            self.rate //= 2
        self.duration = duration
        self.part = round(PART * self.rate)
        n = max(1, int(np.ceil(duration * self.rate)))
        self.levels = []
        while True:
            self.levels.append(np.zeros((n, 2, 2), np.int8))
            if n <= 1024:
                break
            n = -(-n // STEP)
        self.done = np.zeros(-(-len(self.levels[0]) // self.part), bool)

    def put(self, part: int, bins: np.ndarray) -> None:
        a = part * self.part
        self.levels[0][a : a + len(bins)] = bins
        b = a + len(bins)
        for fine, coarse in zip(self.levels, self.levels[1:], strict=False):
            a, b = a // STEP, -(-b // STEP)
            piece = fine[a * STEP : b * STEP]
            at = np.arange(0, len(piece), STEP)
            coarse[a:b, :, 0] = np.minimum.reduceat(piece[..., 0], at)
            coarse[a:b, :, 1] = np.maximum.reduceat(piece[..., 1], at)
        self.done[part] = True

    def missing(self, begin: float, end: float) -> list[int]:
        """Parts that are needed for this time and not there yet."""
        a = max(0, int(begin * self.rate) // self.part)
        b = min(len(self.done), int(end * self.rate) // self.part + 1)
        return [n for n in range(a, b) if not self.done[n]]

    def columns(self, begin: float, per_second: float, count: int) -> tuple[np.ndarray, np.ndarray]:
        """What ``count`` columns show, the first at ``begin`` seconds: columns by channels by (lowest, highest), and
        which of them are known."""
        level = 0
        while level + 1 < len(self.levels) and self.rate / STEP ** (level + 1) >= per_second:
            level += 1
        bins, rate = self.levels[level], self.rate / STEP**level
        edges = (begin + np.arange(count + 1) / per_second) * rate
        first = np.floor(edges[:-1] + 1e-6).astype(np.int64)
        last = np.maximum(first + 1, np.ceil(edges[1:] - 1e-6).astype(np.int64))
        inside = (last > 0) & (first < len(bins))
        first, last = first.clip(0, len(bins) - 1), last.clip(1, len(bins))
        out = np.zeros((count, 2, 2), np.int8)
        start = int(first[0])
        piece = bins[start : int(last[-1])]
        if len(piece):
            pairs = np.stack([first - start, last - start], 1).ravel()
            pairs = np.minimum(pairs, len(piece) - 1)  # ``reduceat`` wants places inside. The last bin is added below.
            out[..., 0] = np.minimum(np.minimum.reduceat(piece[..., 0], pairs)[::2], 0)
            out[..., 1] = np.maximum(np.maximum.reduceat(piece[..., 1], pairs)[::2], 0)
            ends = last - 1 - start
            out[..., 0] = np.minimum(out[..., 0], piece[ends, :, 0])
            out[..., 1] = np.maximum(out[..., 1], piece[ends, :, 1])
        out[~inside] = 0
        known = inside & self.done[(first * STEP**level // self.part).clip(0, len(self.done) - 1)]
        return out, known

    def size(self) -> int:
        return sum(x.nbytes for x in self.levels)


class Maker:
    """Fills a waveform part by part. Belongs to one thread."""

    PER_BIN = 60  # Samples for each bin. Fewer than in the file are enough to see how loud it is.

    def __init__(self, info: MediaInfo, index, track: int, wave: Waveform) -> None:
        self.reader = SoundReader(info, index, track, wave.rate * self.PER_BIN)
        self.wave = wave

    def make(self, part: int) -> None:
        a = part * self.wave.part
        n = min(self.wave.part, len(self.wave.levels[0]) - a)
        samples = np.zeros((n * self.PER_BIN, 2), np.float32)
        at = 0
        for block in self.reader.read(a * self.PER_BIN, (a + n) * self.PER_BIN):
            samples[at : at + len(block)] = block
            at += len(block)
        cells = np.rint(samples * 127).reshape(n, self.PER_BIN, 2)
        self.wave.put(part, np.stack([cells.min(1), cells.max(1)], -1).astype(np.int8))

    def close(self) -> None:
        self.reader.close()


# -- files
def folder() -> Path:
    path = paths.home() / "waveforms"
    path.mkdir(parents=True, exist_ok=True)
    return path


def place(info: MediaInfo, track: int) -> Path:
    """By the file and the track only. The pictures' fingerprint is not enough, as two files can share the pictures."""
    who = f"{VERSION}|{info.fingerprint}|{info.size_bytes}|{info.mtime_ns}|{track}"
    return folder() / f"{hashlib.sha256(who.encode()).hexdigest()[:32]}.npz"


def load(path: Path, duration: float) -> Waveform | None:
    """None if there is none, or if it is damaged. Then it is simply made again."""
    if not path.is_file():
        return None
    wave = Waveform(duration)
    try:
        with np.load(path, allow_pickle=False) as data:
            bins, done = data["bins"], data["done"]
            if int(data["rate"]) != wave.rate or bins.shape != wave.levels[0].shape or len(done) != len(wave.done):
                return None
        for part in np.flatnonzero(done):
            wave.put(int(part), bins[part * wave.part : (part + 1) * wave.part])
        os.utime(path)  # The ones that nobody looked at for the longest time go first.
    except Exception:  # Any kind of damage. zipfile and numpy raise many different things.
        log.info("A waveform cannot be read, so it is made again", exc_info=True)
        return None
    return wave


def save(path: Path, wave: Waveform) -> None:
    partial = path.with_suffix(f".{os.getpid()}.part")
    try:
        with partial.open("wb") as file:
            np.savez_compressed(file, bins=wave.levels[0], done=wave.done, rate=wave.rate)
        partial.replace(path)
        tidy()
    except OSError:
        log.info("The waveform cannot be kept", exc_info=True)
        partial.unlink(missing_ok=True)


def tidy(most: int = KEEP) -> None:
    files = sorted(((s.st_mtime, s.st_size, f) for f in folder().glob("*.npz") if (s := f.stat())), reverse=True)
    total = 0
    for _, size, file in files:
        total += size
        if total > most:
            file.unlink(missing_ok=True)
