"""Running an engine over a stretch of video, within a memory budget, resumably."""

from __future__ import annotations

import gc
import hashlib
import json
import logging
import shutil
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np

from .. import paths
from ..backends import Backend, Sizing
from ..errors import CleanFrameError, OutOfMemory
from ..hardware import memory_budget
from ..media import FrameIndex, FrameReader, MediaInfo, YuvCodec
from ..media.color import planes, to_planar
from ..project import Project
from .composite import Compositor
from .plan import MaskTimeline, Rect, Region, Segment, Window, build_plan, crop_rects, crossfade_weight
from .scenes import THUMB, difference, find_cuts
from .store import ResultStore

log = logging.getLogger(__name__)

ALGORITHM = 3  # Raise when results would change, so old caches are not reused.
SCENE_MARGIN = 20
Report = Callable[[str, float], None]
"""Called with a stage name and 0..1. May raise ``Cancelled`` or block while paused."""


def store_for(project: Project, start: int, stop: int) -> ResultStore:
    """The cache folder for exactly this work. Any change that affects pixels gives a different one."""
    p = project.process
    key = {
        "algorithm": ALGORITHM, "source": project.source, "range": [start, stop],
        "layers": [[x.fingerprint(), x.start, x.stop] for x in project.document.used_layers()],
        "refine": [project.refine.expand, project.refine.feather],
        "backend": p.backend, "context": p.context, "window": p.window,
    }
    digest = hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()[:20]
    return ResultStore(paths.cache_dir() / digest)


def work_range(project: Project, start: int, stop: int) -> tuple[int, int]:
    """The part of ``start..stop`` where anything is masked."""
    layers = project.document.used_layers()
    if not layers:
        raise CleanFrameError("Nothing is marked for removal yet.",
                              "Paint over what you want removed, then try again.")
    a = max(start, min(x.start for x in layers))
    b = min(stop, max(x.stop for x in layers))
    if a >= b:
        raise CleanFrameError("Nothing is marked for removal in this part of the video.",
                              "Move the playhead into the removal range, or change the range.")
    return a, b


def detect_cuts(reader: FrameReader, start: int, stop: int, report: Report) -> list[int]:
    previous, scores = None, np.zeros(stop - start)
    for i, frame in reader.frames(start, stop):
        small = frame.reformat(width=THUMB[0], height=THUMB[1], format="rgb24", interpolation="AREA").to_ndarray()
        thumb = cv2.cvtColor(small, cv2.COLOR_RGB2HSV).astype(np.int16)
        if previous is not None:
            scores[i - start] = difference(previous, thumb)
        previous = thumb
        if i % 16 == 0:
            report("Looking for scene changes", (i - start) / (stop - start))
    return [start + c for c in find_cuts(scores)]


def reconstruct(project: Project, info: MediaInfo, index: FrameIndex, backend: Backend, device: str,
                start: int, stop: int, report: Report) -> ResultStore:
    """Fill ``start..stop`` and return the store holding the results. Finished work is never repeated."""
    start, stop = work_range(project, start, stop)
    store = store_for(project, start, stop)
    timeline = MaskTimeline(project.document, project.refine)
    settings = project.process

    with FrameReader(info, index) as reader:
        meta = store.meta()
        if meta and meta.get("complete"):
            report("Reconstructing", 1.0)
            return store
        if not meta:
            lo, hi = max(0, start - SCENE_MARGIN), min(len(index), stop + SCENE_MARGIN)
            cuts = detect_cuts(reader, lo, hi, report) if backend.temporal else []
            report("Loading the model", 0.0)
            backend.load(device)
            meta = _decide(project, timeline, backend, device, start, stop, cuts, (lo, hi))
            _check_disk(store.folder, meta, stop - start)
            store.save_meta(meta)
        else:
            report("Loading the model", 0.0)
            backend.load(device)
        regions = _plan_from(meta, timeline)
        compositor = Compositor(timeline, store)

        total = sum(s.stop - s.start for r in regions for s in r.segments)
        done = 0
        for number, region in enumerate(regions):
            sizing = Sizing(**meta["sizing"][number])
            # Memory is measured again because a resumed job may start with less of it free.
            backend.sizing(region.rect.h, region.rect.w, memory_budget(device, settings.vram_limit_gb))
            if device == "cuda" and _first_use(backend, region.rect):
                report("Tuning the graphics card for this picture size (first time only)", 0.0)
            for segment in region.segments:
                runner = _SegmentRunner(reader, backend, timeline, compositor, store, number, region, segment, sizing)
                runner.run(lambda f, done=done, n=segment.stop - segment.start:
                           report("Reconstructing", (done + f * n) / total))
                done += segment.stop - segment.start
                meta["lowest_scale"] = min(meta.get("lowest_scale", 1.0), runner.lowest)
        store.save_meta({**meta, "complete": True})
    report("Reconstructing", 1.0)
    return store


def _decide(project: Project, timeline: MaskTimeline, backend: Backend, device: str, start: int, stop: int,
            cuts: list[int], known: tuple[int, int]) -> dict:
    settings = project.process
    context = settings.context * backend.context
    rects = crop_rects(timeline.union(start, stop), context)
    budget = memory_budget(device, settings.vram_limit_gb)
    ram = memory_budget("cpu", None, settings.ram_limit_gb)
    sizing = []
    for r in rects:
        s = backend.sizing(r.h, r.w, budget)
        fits = max(8, ram // (r.w * r.h * 3 * 4))  # Input, output and blending buffers per frame.
        window = min(settings.window or s.window, fits)
        sizing.append(replace(s, window=window, overlap=min(s.overlap, window // 3)))
    return {
        "rects": [[r.x, r.y, r.w, r.h] for r in rects], "sizing": [vars(s) for s in sizing], "cuts": cuts,
        "range": [start, stop], "known": list(known), "context": context, "backend": backend.id, "complete": False,
    }


def _plan_from(meta: dict, timeline: MaskTimeline) -> list[Region]:
    start, stop = meta["range"]
    regions = []
    for n, s in enumerate(meta["sizing"]):
        shots = [meta["known"][0], *meta["cuts"]]  # Never reach beyond the part checked for cuts.
        plan = build_plan(timeline, start, stop, shots, window=s["window"], overlap=s["overlap"], lead=s["lead"],
                          context=meta["context"], limit=meta["known"][1])
        regions.append(plan[n])
    return regions


def _first_use(backend: Backend, rect: Rect) -> bool:
    """Is this the first time this engine meets a crop of this size on this computer?"""
    seen = paths.home() / "gpu-kernels" / "sizes.txt"
    key = f"{backend.id} {rect.w}x{rect.h}"
    if seen.exists() and key in seen.read_text(encoding="utf-8").splitlines():
        return False
    seen.parent.mkdir(parents=True, exist_ok=True)
    with seen.open("a", encoding="utf-8") as f:
        f.write(key + "\n")
    return True


def _check_disk(folder: Path, meta: dict, frames: int) -> None:
    need = sum(w * h * 3 for _, _, w, h in meta["rects"]) * frames // 3 + (100 << 20)
    folder.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(folder).free
    if free < need:
        raise CleanFrameError(
            f"There may not be enough disk space: about {need / 1e9:.1f} GB is needed and {free / 1e9:.1f} GB is free.",
            f"Free some space, or shorten the removal range. Temporary results are kept in {folder.parent}.")


class _SegmentRunner:
    """One segment of one region: read crops, run windows, crossfade where they overlap, and save."""

    def __init__(self, reader: FrameReader, backend: Backend, timeline: MaskTimeline, compositor: Compositor,
                 store: ResultStore, number: int, region: Region, segment: Segment, sizing: Sizing) -> None:
        self.reader, self.backend, self.timeline = reader, backend, timeline
        self.compositor, self.store, self.number = compositor, store, number
        self.rect, self.segment, self.sizing = region.rect, segment, sizing
        self.crops: dict[int, np.ndarray] = {}
        self.pending: dict[int, tuple[np.ndarray, float]] = {}
        self.lowest = sizing.scale  # The lowest resolution really used, after any shortage of memory.

    def run(self, report: Callable[[float], None]) -> None:
        seg, windows = self.segment, self.segment.windows
        saved = {i for i in range(seg.start, seg.stop) if self.store.has(self.number, i)}
        first_missing = next((i for i in range(seg.start, seg.stop) if i not in saved), None)
        if first_missing is None:
            return
        for n, window in enumerate(windows):
            if window.stop <= first_missing:
                continue  # Any window that touches a missing frame is needed, to rebuild its crossfade.
            self._load(window)
            frames = np.stack([self.crops[i] for i in range(window.start, window.stop)])
            masks = np.stack([self.timeline.removal(i, self.rect) for i in range(window.start, window.stop)])
            result = self._infer(frames, masks, self.sizing.scale,
                                 lambda f, n=n: report((n + f) / len(windows)))
            self._accumulate(windows, n, result)
            following = windows[n + 1] if n + 1 < len(windows) else None
            self._save(following.start if following else seg.stop, saved)
            for i in [i for i in self.crops if following and i < following.start]:
                del self.crops[i]
        self.crops.clear()

    def _load(self, window: Window) -> None:
        missing = [i for i in range(window.start, window.stop) if i not in self.crops]
        if not missing:
            return
        r = self.rect
        for i, frame in self.reader.frames(missing[0], window.stop):
            frame = to_planar(frame)
            rgb = YuvCodec.for_frame(frame).crop_rgb(planes(frame), r.x, r.y, r.w, r.h)
            self.crops[i] = np.rint(rgb * 255).astype(np.uint8)
        # A damaged file can skip frames; stand in the nearest one so timing is unaffected.
        for i in missing:
            if i not in self.crops:
                near = min(self.crops, key=lambda k: abs(k - i), default=None)
                if near is None:
                    raise CleanFrameError("This part of the video could not be decoded.", "The file may be damaged.")
                self.crops[i] = self.crops[near]

    def _infer(self, frames: np.ndarray, masks: np.ndarray, scale: float, tick) -> np.ndarray:
        n = len(frames)
        try:
            return self._scaled(frames, masks, scale, tick)
        except OutOfMemory:
            if n < 2 * 12 and scale <= 0.3:
                raise
        # Retry only out here: until the except block ends, the exception keeps everything the failed attempt had on
        # the GPU alive.
        gc.collect()
        self.backend.free_cache()
        if n >= 2 * 12:
            log.warning("Out of memory with %d frames; trying two shorter runs", n)
            half, lap = n // 2, 4
            a = self._infer(frames[: half + lap], masks[: half + lap], scale, lambda f: tick(f / 2))
            b = self._infer(frames[half - lap :], masks[half - lap :], scale, lambda f: tick(0.5 + f / 2))
            out = np.concatenate([a[: half - lap], b])
            for k in range(2 * lap):
                w = (k + 1) / (2 * lap + 1)
                i = half - lap + k
                out[i] = np.rint(a[i] * (1 - w) + b[k] * w).astype(np.uint8)
            return out
        log.warning("Out of memory with %d frames; working at lower resolution", n)
        self.lowest = min(self.lowest, scale * 0.75)
        return self._infer(frames, masks, scale * 0.75, tick)

    def _scaled(self, frames: np.ndarray, masks: np.ndarray, scale: float, tick) -> np.ndarray:
        if scale >= 0.999:
            return self.backend.inpaint(frames, masks, tick)
        h, w = masks.shape[1:]
        size = max(64, round(w * scale / 8) * 8), max(64, round(h * scale / 8) * 8)
        small = np.stack([cv2.resize(f, size, interpolation=cv2.INTER_AREA) for f in frames])
        hole = np.stack([cv2.resize(m.astype(np.float32), size, interpolation=cv2.INTER_AREA) > 0 for m in masks])
        filled = self.backend.inpaint(small, hole, tick)
        out = frames.copy()
        for k in range(len(out)):
            large = cv2.resize(filled[k], (w, h), interpolation=cv2.INTER_CUBIC)
            out[k][masks[k]] = large[masks[k]]
        return out

    def _accumulate(self, windows: list[Window], n: int, result: np.ndarray) -> None:
        window = windows[n]
        before = windows[n - 1] if n else None
        after = windows[n + 1] if n + 1 < len(windows) else None
        for i in range(max(window.start, self.segment.start), min(window.stop, self.segment.stop)):
            pixels = self.compositor.extract(self.number, i, result[i - window.start]).astype(np.float32)
            weight = crossfade_weight(window, i, before, after)
            total, share = self.pending.get(i, (0.0, 0.0))
            self.pending[i] = total + pixels * weight, share + weight

    def _save(self, before: int, saved: set[int]) -> None:
        """Write frames no later window will touch."""
        ready = sorted(i for i in self.pending if i < before)
        fresh = [i for i in ready if i not in saved]
        if fresh:
            pixels = [np.rint(self.pending[i][0] / self.pending[i][1]).astype(np.uint8) for i in fresh]
            self.store.write(self.number, fresh, pixels)
        for i in ready:
            del self.pending[i]
