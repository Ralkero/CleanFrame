"""Running engines over the runs of frames that have no usable result yet, within a memory budget."""

from __future__ import annotations

import gc
import logging
import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

import cv2
import numpy as np

from .. import __version__, paths
from ..backends import Backend, Sizing, create
from ..backends.registry import BACKENDS
from ..errors import CleanFrameError, OutOfMemory
from ..hardware import memory_budget
from ..media import FrameIndex, FrameReader, MediaInfo, YuvCodec
from ..media.color import planes, to_planar
from ..models.catalog import CATALOG
from ..project import Project
from .course import Course, render_cost, render_kind
from .integrity import UNREAD, InputError, spans, stand_ins, words
from .plan import Rect, Window, reach
from .resolve import Piece, Resolution, policy, runs_of
from .scenes import walk
from .shape import ShapeCache
from .store import Library, check_space, delete, set_aside

log = logging.getLogger(__name__)

STILL_RUN = 8  # Frames per file for engines that do not look at neighbours.
QUICK_LEAD = 10  # Context on each side of a single-frame check.
Report = Callable[[str, float], None]
"""Called with a stage name and 0..1. May raise ``Cancelled`` or block while paused. If it has an ``event`` method, that
is told about finished runs and messages for the user."""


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


EVENTS = 200


@dataclass
class Summary:
    """What a job did. Every number is counted, not derived from what should have happened."""

    areas_ready: int = 0  # Areas that needed nothing.
    areas_worked: int = 0
    frames_reused: int = 0  # Repaired frames, counted per area, that were already finished.
    frames_rendered: int = 0
    runs_reused: int = 0
    runs_rendered: int = 0
    calls: int = 0  # Times an engine was started on a run of frames.
    failed_calls: int = 0  # Of those, how many ran out of memory.
    frames_inferred: int = 0  # Frames given to engines, context included.
    repaired_files: int = 0  # Damaged results that were made again.
    scale: float = 1.0
    seconds: dict = field(default_factory=lambda: dict.fromkeys(
        ("lookup", "verify", "scan", "load_model", "decode", "inference", "save"), 0.0))
    log: list = field(default_factory=list)  # One entry per run rendered: area, start, stop.
    # Frames an engine needed that could not be read, and which frame it was given for each. Those of results that
    # were made earlier and used again are here too, with ``made`` saying which is which.
    stand_ins: list = field(default_factory=list)
    # What was done because memory ran out, in the order it happened: a run cut in two, shorter runs from then on,
    # or smaller pictures. At most ``EVENTS`` are kept, and ``events_dropped`` counts the rest.
    events: list = field(default_factory=list)
    events_dropped: int = 0
    message: str = ""

    def note(self, **event) -> None:
        if len(self.events) < EVENTS:
            self.events.append(event)
        else:
            self.events_dropped += 1


def model_identity(model_id: str | None) -> str:
    """Which weights and code an engine runs, as the catalog knows them. Empty for engines without a model."""
    spec = CATALOG.get(model_id or "")
    return f"{spec.name} {spec.identity}" if spec else ""


class Engines:
    """The engines in use. At most one is loaded, and it stays loaded between jobs."""

    def __init__(self, make: Callable[[str], Backend] = create) -> None:
        self.make = make
        self.wanted = "auto"
        self._all: dict[str, Backend] = {}

    def get(self, backend_id: str) -> Backend:
        if backend_id not in self._all:
            self._all[backend_id] = self.make(backend_id)
        return self._all[backend_id]

    def device(self, engine: Backend) -> str:
        if self.wanted == "auto":
            return "cuda" if "cuda" in engine.devices and not engine.unavailable_reason("cuda") else "cpu"
        return self.wanted if self.wanted in engine.devices else "cpu"

    def loaded(self) -> str:
        return next((k for k, e in self._all.items() if e.device), "")

    def load(self, engine: Backend, device: str) -> None:
        for other in self._all.values():
            if other is not engine and other.device:
                other.unload()
        engine.load(device)

    def unload(self) -> None:
        for engine in self._all.values():
            engine.unload()


TRIAL = 3  # Runs of a new recipe during which running out of memory still changes the run length.


class _TooLong(Exception):
    """The chosen run length does not fit in memory after all."""


class _Clock:
    def __init__(self, seconds: dict, name: str) -> None:
        self.seconds, self.name = seconds, name

    def __enter__(self) -> None:
        self.began = time.perf_counter()

    def __exit__(self, *_exc) -> None:
        self.seconds[self.name] += time.perf_counter() - self.began


def titles(pieces: list[Piece]) -> dict[int, str]:
    """What people read while each piece is made, by ``id``. Paint in places far from each other is one area but
    several pieces, one after the other, and each goes through the whole video."""
    spots: dict[str, list[Piece]] = {}
    for p in pieces:
        spots.setdefault(p.area.id, []).append(p)
    out = {}
    for own in spots.values():
        for k, p in enumerate(own, 1):
            if len(own) == 1:
                out[id(p)] = p.area.name
            elif len(spots) == 1 and re.fullmatch(r"Area \d+", p.area.name):  # Nothing else could be meant.
                out[id(p)] = f"Area {k} of {len(own)}"
            else:
                out[id(p)] = f"{p.area.name}, spot {k} of {len(own)}"
    return out


class Job:
    """One request: some ranges of frames, for all areas or some of them."""

    def __init__(self, project: Project, info: MediaInfo, index: FrameIndex, engines: Engines, report: Report, *,
                 library: Library | None = None, shapes: ShapeCache | None = None) -> None:
        self.project, self.info, self.index, self.report = project, info, index, report
        self.course = getattr(report, "course", None) or Course(report)
        self.engines = engines
        engines.wanted = project.process.device
        self.library = library or Library()
        self.summary = Summary()
        self.event = getattr(report, "event", lambda **_kw: None)
        self._first: tuple | None = None  # A result that was made while settling the run length.
        self._strict = False
        self._stood: dict[tuple[int, Window], dict[int, int]] = {}  # Stand-ins of the runs inferred in this job.
        self._retried: dict[tuple[int, Window], int] = {}  # And how often each ran out of memory.
        self._now: tuple[str, list[int]] = ("", [])  # The area and run that an engine is working on.
        self._tries = 0
        self.limits: dict[tuple, int] = {}  # Longest run that fits in memory, by engine, size and scale.
        with self._timed("lookup"):
            self.found = Resolution(project.document, project.defaults(), len(index), info.fingerprint, self.library,
                                    shapes or ShapeCache(), project_id=project.id,
                                    **policy(project.process))

    def _timed(self, name: str) -> _Clock:
        return _Clock(self.summary.seconds, name)

    def run(self, ranges: list[tuple[int, int]], *, areas: list[str] | None = None, force: bool = False,
            quick: bool = False, only: list[tuple[int, int]] | None = None) -> Summary:
        """Make sure every range is finished. ``force`` repeats finished runs, and ``quick`` makes a disposable
        check of single frames from little context. ``only``: of the finished runs, repeat just those that begin and
        end at these frames, and leave the ones that overlap them alone."""
        self._only = None if only is None else {tuple(w) for w in only}
        if self.found.empty:
            raise CleanFrameError(f"“{self.found.empty[0]}” is so thin that nothing is left of it after shrinking.",
                                  "Raise “Expand area” for it, or switch the area off.")
        pieces = [p for p in self.found.active() if areas is None or p.area.id in areas]
        self.ranges = ranges = [r for r in ranges if any(p.area.start < r[1] and r[0] < p.area.stop for p in pieces)]
        if not pieces or not ranges:
            work_range(self.project, 0, 0)  # Explains what is missing.
        s = self.summary
        with FrameReader(self.info, self.index) as self.reader:
            if quick:
                return self._quick(pieces, ranges)
            before = {id(p): p.ready.copy() for p in pieces}
            todo = self._plan(pieces, ranges, force)
            wanted = np.zeros(len(self.index), bool)
            for a, b in ranges:
                wanted[a:b] = True
            self._describe(pieces, todo, wanted, force)
            self._note_use(pieces)
            total = sum(w.stop - w.start for _, ws in todo for w in ws)
            done, cost = 0, {id(p): self._cost(p, sum(w.stop - w.start for w in ws)) for p, ws in todo}
            self._expect([(p, sum(w.stop - w.start for w in ws)) for p, ws in todo if ws])
            spent, whole, names = 0.0, sum(cost.values()), titles(pieces)
            # One engine at a time, beginning with the one that is loaded.
            order = sorted(((p, ws) for p, ws in todo if ws), key=lambda t: (
                t[0].settings.backend != self.engines.loaded(), t[0].settings.backend))
            for step, (piece, windows) in enumerate(order, 1):
                name, own = names[id(piece)], cost[id(piece)]
                size = sum(w.stop - w.start for w in windows)

                def tell(f: float, at: float, d=done, n=size, name=name, before=spent, own=own, p=piece,
                         k=step) -> None:
                    self.course("render", f"Rendering {name}", (before + f * own) / whole, area=name,
                                layer=p.area.id, at=round(at), engine=p.settings.backend,
                                frames=[round(d + f * n), total], size=[p.region.rect.w, p.region.rect.h],
                                scale=p.sizing["scale"], window=p.sizing["window"] if p.temporal else 0,
                                own=own * (1 - f), step=[k, len(order)])

                tell(0.0, piece.span(windows[0])[0])
                self._run_piece(piece, windows, piece.area.name, tell)
                done += size
                spent += own
            with self._timed("lookup"):
                self.found.look_up()
            now = {(area, a, b) for area, a, b in s.log}
            s.stand_ins = [{**e, "made": "now" if (e["area_id"], *e["window"]) in now else "earlier"}
                           for a, b in ranges for e in self.found.stood_in(a, b)
                           if areas is None or e["area_id"] in areas]
            s.stand_ins = [e for n, e in enumerate(s.stand_ins) if e not in s.stand_ins[:n]]
            for p in pieces:
                here = wanted & p.ready
                old = before[id(p)] & here
                if force:  # Whatever was made again is not counted as used again.
                    for area, a, b in s.log:
                        if area == p.area.id:
                            old[a:b] = False
                s.frames_reused += int(np.count_nonzero(old))
                s.frames_rendered += int(np.count_nonzero(here & ~old))
            s.scale = min((self._scale(p, wanted) for p, windows in todo if windows), default=1.0)
        self.course("render", "Rendering", 1.0)
        return s

    # -- deciding
    def _speed(self, piece: Piece) -> tuple[str, float]:
        """What to look for among earlier speeds, and how many pixels the engine sees of each frame."""
        r, scale = piece.region.rect, (piece.sizing or {}).get("scale", 1.0)
        engine = self.engines.get(piece.settings.backend)
        return render_kind(piece.settings.backend, self.engines.device(engine)), r.w * r.h * scale * scale

    def _cost(self, piece: Piece, frames: int) -> float:
        kind, pixels = self._speed(piece)
        if (each := self.course.speeds.seconds(kind, pixels)) is not None:
            return each * frames
        r, scale = piece.region.rect, (piece.sizing or {}).get("scale", 1.0)
        return render_cost(piece.settings.backend, frames, r.w, r.h, scale)

    def _expect(self, todo: list[tuple[Piece, int]]) -> None:
        """Tell the course how much there is to render."""
        speeds, busy = self.course.speeds, [(p, n) for p, n in todo if n]
        known = all(speeds.seconds(*self._speed(p)) is not None for p, _ in busy)
        self.course.expect("render", sum(self._cost(p, n) for p, n in busy), known)
        new = {p.settings.backend for p, _ in busy if BACKENDS[p.settings.backend].model_id} - {self.engines.loaded()}
        self.course.lead = sum(speeds.seconds(f"load {name}") or 0.0 for name in new)

    def _plan(self, pieces: list[Piece], ranges: list[tuple[int, int]], force: bool) -> list[tuple[Piece, list]]:
        for piece in pieces:
            if piece.sizing is None:
                piece.sizing = self._sizing(piece)
                piece.planned = dict(piece.sizing)
        # Until it is known what is missing, expect that everything has to be made that is not ready yet.
        self._expect([(p, sum(int(np.count_nonzero(~p.ready[a:b] | (force and self._only is None)))
                              for a, b in ranges)) for p in pieces])
        self._scan([p for p in pieces if p.temporal], ranges)
        with self._timed("lookup"):
            self.found.look_up(pieces)
        todo = []
        for piece in pieces:
            if piece.runs and piece.store.recipe() is None:
                self._save_recipe(piece)  # Its description was lost, but the runs turned out to fit.
            windows = sorted({w for a, b in ranges for w in piece.windows(a, b, self.found.cuts)})
            have = [w for w in windows if w in piece.runs]
            with self._timed("verify"):
                for n, w in enumerate(have):
                    self.course("verify", "Checking finished work", n / len(have))
                    if not force and not piece.store.verify(piece.runs[w], piece.count):
                        piece.damaged.append(piece.runs[w].path)
            if piece.damaged:
                self.summary.repaired_files += len(piece.damaged)
                for path in piece.damaged:
                    set_aside(path)
                piece.look_up(self.found.cuts)
            again = [w for w in windows if force and (self._only is None or (w.start, w.stop) in self._only)]
            missing = [w for w in windows if w in again or w not in piece.runs]
            self.summary.runs_reused += len(windows) - len(missing)
            self.summary.runs_rendered += len(missing)
            todo.append((piece, missing))
        return todo

    def _sizing(self, piece: Piece) -> dict:
        """How long the runs are and at what resolution. Decided once per recipe and then kept, so a different
        amount of free memory later neither invalidates results nor changes how the rest looks."""
        kind = BACKENDS[piece.settings.backend]
        if not kind.temporal:
            return asdict(Sizing(window=STILL_RUN))
        engine = self.engines.get(piece.settings.backend)
        device = self.engines.device(engine)
        r = piece.region.rect
        s = engine.sizing(r.h, r.w, memory_budget(device, self.project.process.vram_limit_gb))
        ram = memory_budget("cpu", None, self.project.process.ram_limit_gb)
        fits = max(8, ram // (r.w * r.h * 3 * 4))  # Input, output and blending buffers per frame.
        window = max(8, min(piece.settings.window or s.window, fits))
        return asdict(replace(s, window=window, overlap=min(s.overlap, window // 3)))

    def _scan(self, pieces: list[Piece], ranges: list[tuple[int, int]]) -> None:
        """Find the scene cuts that matter for these ranges, looking only at frames not examined before."""
        if not pieces:
            return
        scenes, far = self.found.scenes, max(reach(p.sizing["window"]) for p in pieces)
        todo = [gap for a, b in ranges for gap in scenes.unknown(max(0, a - far), min(len(self.index), b + far))]
        total, done = sum(b - a for a, b in todo), 0
        pixels = self.info.width * self.info.height
        self.course.expect_like("scan", f"scan {self.info.codec}", pixels, total)
        began = self._clock()
        with self._timed("scan"):
            for a, b in todo:
                for lo in range(a, b, 2000):
                    hi = min(b, lo + 2000)
                    n = hi - lo
                    scores = scene_scores(self.reader, lo, hi, lambda f, d=done, n=n: self.course(
                        "scan", "Looking for scene changes", (d + f * n) / total))
                    scenes.record(lo, scores)
                    done += n
            self.found.cuts = scenes.cuts()
        if total >= 200:
            self.course.speeds.learn(f"scan {self.info.codec}", pixels, (self._clock() - began) / total)

    def _clock(self) -> float:
        """Time without pauses."""
        return time.monotonic() - getattr(self.report, "rested", 0.0)

    def _describe(self, pieces: list[Piece], todo: list[tuple[Piece, list]], wanted: np.ndarray, force: bool) -> None:
        """Say in plain words what will be reused and what has to be made."""
        s = self.summary
        by_area: dict[str, list] = {}
        for piece, windows in todo:
            need = wanted[piece.area.start : piece.area.stop].sum()
            have = need if not windows else 0 if force else (wanted & piece.ready).sum()
            row = by_area.setdefault(piece.area.id, [piece.area.name, 0, 0, 0])
            row[1] += len(windows)
            row[2] += int(have)
            row[3] += int(need)
        ready = [r for r in by_area.values() if not r[1]]
        work = [r for r in by_area.values() if r[1]]
        s.areas_ready, s.areas_worked = len(ready), len(work)
        have, need = sum(r[2] for r in by_area.values()), sum(r[3] for r in by_area.values())

        def areas(n: int) -> str:
            return f"{n} area{'s' * (n != 1)}"

        if not work:
            text = "Preview loaded from saved results." if len(ready) == 1 else "All selected areas are ready."
        elif force:
            text = f"Rendering {areas(len(work))} again, as you asked."
        elif ready:
            text = f"{areas(len(ready)).capitalize()} already rendered. Processing {areas(len(work))}."
        elif have:
            text = f"{have} frames reused. Rendering {need - have} more."
        else:
            text = f"Rendering {areas(len(work))}."
        if work and ready and have > sum(r[3] for r in ready):
            text += f" {have / need:.0%} of the work was already done."
        blocked = [f"“{p.area.name}” touches {' and '.join(f'“{n}”' for n in p.blocked)}, so that part of it has to be "
                   "made again with both removed." for p, windows in todo if windows and p.blocked]
        if s.repaired_files:
            blocked.append(f"{s.repaired_files} damaged result file{'s' * (s.repaired_files != 1)} will be made again.")
        self.course.status(reused=[have, need])
        s.message = " ".join([text, *dict.fromkeys(blocked)])
        self.event(note=s.message)

    def _note_use(self, pieces: list[Piece]) -> None:
        states = [a for a in self.found.areas() if any(p.area.id == a.id for p in pieces)]
        self.library.note_use(self.project.id, self.info.fingerprint, Path(self.info.path).name, {
            a.id: {"name": a.name, "recipes": a.recipes, "look": a.looks} for a in states})

    @staticmethod
    def _scale(piece: Piece, wanted: np.ndarray) -> float:
        heads = [piece.store.head(e) for w, e in piece.runs.items() if wanted[w.start : w.stop].any()]
        return min((h.get("scale", 1.0) for h in heads), default=1.0)

    # -- running
    def _load(self, piece: Piece) -> tuple[Backend, str]:
        engine = self.engines.get(piece.settings.backend)
        device = self.engines.device(engine)
        if engine.device != device:
            self.report("Loading the model", 0.0)
            began = self._clock()
            with self._timed("load_model"):
                self.engines.load(engine, device)
            self.course.speeds.learn(f"load {engine.id}", 1, self._clock() - began)
        self.course.lead = 0.0
        return engine, device

    def _run_piece(self, piece: Piece, windows: list[Window], name: str,
                   report: Callable[[float, float], None]) -> None:
        """``report`` is told the share that is done, and which frame that is."""
        engine, device = self._load(piece)
        r = piece.region.rect
        # Measured again for every job, because the memory limit is enforced and may have changed.
        engine.sizing(r.h, r.w, memory_budget(device, self.project.process.vram_limit_gb))
        if device == "cuda" and _first_use(engine, r):
            self.report("Tuning the graphics card for this picture size (first time only)", 0.0)
        store, trial = piece.store, 0
        if store.recipe() is None:
            if piece.temporal:
                windows, trial = self._fit(engine, piece, windows), TRIAL
            self._save_recipe(piece)
        per_frame = piece.count * 3
        crops: dict[int, np.ndarray] = {}
        total, done, reached = sum(w.stop - w.start for w in windows), 0, 0
        steady = None  # When the second run began. The first one may include tuning.
        for n_done, window in enumerate(windows):
            if n_done == 1:
                steady = self._clock(), done
            check_space(store.folder, per_frame * (window.stop - window.start))
            self.event(area=piece.area.id, busy=list(piece.span(window)))
            for i in [i for i in crops if not window.start <= i < window.stop]:
                del crops[i]
            n = window.stop - window.start
            begin, end = piece.span(window)
            if begin < reached < end:  # Runs overlap, but what is shown should not step back each time.
                begin = reached
            reached = end
            self._strict = n_done < trial
            try:
                result, scale = self._first or self._infer_window(
                    engine, piece, window, crops, piece.sizing["scale"],
                    lambda f, d=done, n=n, a=begin, b=end: report((d + f * n) / total, a + f * (b - a)))
            except _TooLong:
                # It fitted at first, but only just. Starting over with a shorter length costs a run or two; splitting
                # every later run in half would cost far more, and give each less to work with.
                for made in windows[:n_done]:
                    for entry in store.entries()[0]:
                        if entry.window == made:
                            delete(entry.path)
                    self.summary.log.remove([piece.area.id, made.start, made.stop])
                windows = self._shorten(engine, piece, windows)
                (store.folder / "recipe.json").unlink(missing_ok=True)
                return self._run_piece(piece, windows, name, report)
            finally:
                self._strict = False
            self._first = None
            with self._timed("save"):
                first, last = piece.span(window)
                pixels = [piece.region.extract(result[i - window.start]) for i in range(first, last)]
                tag, near = piece.surroundings(window)
                store.write(window, first, pixels, tag, {"near": near, "scale": scale, "device": device,
                                                         "area": name, **self._provenance(piece, window)})
            self.summary.log.append([piece.area.id, window.start, window.stop])
            done += n
            self.event(area=piece.area.id, finished=[first, last])
        if steady and (made := done - steady[1]) >= 16 and (took := self._clock() - steady[0]) >= 1:
            kind, pixels = self._speed(piece)
            self.course.speeds.learn(kind, pixels, took / made, crop=r.w * r.h, scale=piece.sizing["scale"],
                                     window=piece.sizing["window"])

    @staticmethod
    def _save_recipe(piece: Piece) -> None:
        r = piece.region.rect
        piece.store.save_recipe({"sizing": piece.sizing, "engine": piece.settings.backend, "crop": [r.x, r.y, r.w, r.h],
                                 "settings": asdict(piece.settings),
                                 **({"planned": piece.planned} if piece.planned else {})})

    def _fit(self, engine: Backend, piece: Piece, windows: list[Window]) -> list[Window]:
        """Settle the run length of a new recipe by trying it. The estimate of what fits is sometimes too high, and
        a slightly shorter length is faster and better than splitting every run in two."""
        while True:
            # The longest one decides; a scene cut may have made the first very short.
            windows = sorted(windows, key=lambda w: (w.start - w.stop, w.start))
            windows[1:] = sorted(windows[1:])
            self._strict = piece.sizing["window"] >= 32 or piece.sizing["scale"] > 0.35
            try:
                self._first = self._infer_window(engine, piece, windows[0], {}, piece.sizing["scale"], lambda f: None)
                return windows
            except _TooLong:
                pass
            finally:
                self._strict = False
            windows = self._shorten(engine, piece, windows)

    def _shorten(self, engine: Backend, piece: Piece, windows: list[Window]) -> list[Window]:
        """Choose the next smaller size, and return the runs that this makes necessary."""
        s = piece.sizing
        if s["window"] >= 32:
            window = max(24, s["window"] * 4 // 5)
            piece.sizing = {**s, "window": window, "overlap": min(s["overlap"], window // 3)}
            self.summary.note(what="window", area=piece.area.name, was=s["window"], now=window)
        else:
            piece.sizing = {**s, "scale": max(0.3, round(s["scale"] - 0.05, 2))}
            self.summary.note(what="scale", area=piece.area.name, was=s["scale"], now=piece.sizing["scale"])
        gc.collect()
        engine.free_cache()
        found = sorted({w for a, b in self.ranges for w in piece.windows(a, b, self.found.cuts)})
        self.summary.runs_rendered += len(found) - len(windows)
        return found

    def _infer_window(self, engine: Backend, piece: Piece, window: Window, crops: dict[int, np.ndarray], scale: float,
                      tick: Callable[[float], None]) -> tuple[np.ndarray, float]:
        with self._timed("decode"):
            stood = self._stood[id(piece), window] = self._read(piece, window, crops)
        frames = np.stack([crops[stood.get(i, i)] for i in range(window.start, window.stop)])
        masks = np.zeros(frames.shape[:3], bool)
        a, b = piece.span(window)
        if a < b:
            masks[a - window.start : b - window.start] = piece.region.hole
        for n in piece.neighbours:
            if part := n.part(window):
                masks[part[0] - window.start : part[1] - window.start] |= n.hole
        self.lowest = scale
        self._now, self._tries = (piece.area.name, [window.start, window.stop]), 0
        try:
            return self._infer(engine, frames, masks, scale, tick), self.lowest
        finally:
            self._retried[id(piece), window] = self._tries

    def _provenance(self, piece: Piece, window: Window) -> dict:
        """What a result has to say about how it was made, beyond its pixels."""
        stood = self._stood.get((id(piece), window))
        kind = BACKENDS[piece.settings.backend]
        # For the report of a job, also when this result is used again much later. See pipeline/diagnostics.py.
        # No time of day: the same work must give the same file, and the file has a date of its own.
        sizing = piece.sizing or {}  # A check of single frames has none.
        made = {"engine": piece.settings.backend, "model": model_identity(kind.model_id),
                "window": sizing.get("window", 0) if piece.temporal else 0, "planned_scale": sizing.get("scale", 1.0),
                "retries": self._retried.get((id(piece), window), 0), "app": __version__}
        return made | ({"stood_in": sorted(map(list, stood.items())), "stood_reason": UNREAD} if stood else {})

    def _read(self, piece: Piece, window: Window, crops: dict[int, np.ndarray]) -> dict[int, int]:
        """Put the pictures of a run into ``crops``. A damaged file can leave frames out. Returns which other frame
        stands in for each of those, so that the others keep their places. ``crops`` only ever holds real ones."""
        r = piece.region.rect
        missing = [i for i in range(window.start, window.stop) if i not in crops]
        if not missing:
            return {}
        for i, frame in self.reader.frames(missing[0], window.stop):
            frame = to_planar(frame)
            rgb = YuvCodec.for_frame(frame).crop_rgb(planes(frame), r.x, r.y, r.w, r.h)
            crops[i] = np.rint(rgb * 255).astype(np.uint8)
        gone = [i for i in missing if i not in crops]
        if not gone:
            return {}
        process, name, said = self.project.process, piece.area.name, words(spans(gone))
        details = {"area": name, "area_id": piece.area.id, "window": [window.start, window.stop],
                   "unread": spans(gone), "reason": UNREAD, "strict_input": process.strict_input,
                   "stand_in_limit": process.stand_in_limit}
        needed = (f"“{name}” needs {'it' if len(gone) == 1 else 'them'} to reconstruct frames {window.start + 1} to "
                  f"{window.stop}.")
        if process.strict_input:
            raise InputError(f"{said.capitalize()} of the video cannot be read.",
                             f"{needed} The file may be damaged. Nothing was made from other frames in their place, "
                             "because “Only from frames that can be read” is on under Processing.", details)
        have = [i for i in crops if window.start <= i < window.stop]
        stood, lost = stand_ins(gone, have, self.found.scenes.cuts(), process.stand_in_limit)
        if lost:
            limit = process.stand_in_limit
            raise InputError(
                f"{words(spans(lost)).capitalize()} of the video cannot be read, and no readable frame of the same "
                f"scene is within {limit} frame{'s' * (limit != 1)}.",
                f"{needed} The file may be damaged. A frame from farther away can stand in if you raise “Bridge "
                "unreadable frames” under Processing, which may show as a jump.", {**details, "lost": spans(lost)})
        log.warning("Stand-ins for %s, frames %d to %d: %s", name, window.start, window.stop, stood)
        return stood

    def _infer(self, engine: Backend, frames: np.ndarray, masks: np.ndarray, scale: float, tick) -> np.ndarray:
        n = len(frames)
        size = engine.id, frames.shape[1:3], round(scale, 3)
        if n <= self.limits.get(size, n):
            try:
                return self._scaled(engine, frames, masks, scale, tick)
            except OutOfMemory:
                self.summary.failed_calls += 1
                self._tries += 1
                then = "nothing smaller is left" if n < 2 * 12 and scale <= 0.3 else \
                    "shorter runs" if self._strict else "run cut in two" if n >= 2 * 12 else "smaller pictures"
                self.summary.note(what="memory", area=self._now[0], window=self._now[1], frames=n,
                                  scale=round(scale, 3), then=then)
                if n < 2 * 12 and scale <= 0.3:
                    raise
            if self._strict:
                raise _TooLong
            # Remember it: trying the full length again for every run would waste most of the time on failures.
            self.limits[size] = n - 1
            log.warning("Out of memory with %d frames of %dx%d at %.0f%%", n, frames.shape[2], frames.shape[1],
                        scale * 100)
        # Retry only out here: until the except block ends, the exception keeps everything the failed attempt had on
        # the GPU alive.
        gc.collect()
        engine.free_cache()
        if n >= 2 * 12:
            half, lap = n // 2, 4
            a = self._infer(engine, frames[: half + lap], masks[: half + lap], scale, lambda f: tick(f / 2))
            b = self._infer(engine, frames[half - lap :], masks[half - lap :], scale, lambda f: tick(0.5 + f / 2))
            out = np.concatenate([a[: half - lap], b])
            for k in range(2 * lap):
                w = (k + 1) / (2 * lap + 1)
                i = half - lap + k
                out[i] = np.rint(a[i] * (1 - w) + b[k] * w).astype(np.uint8)
            return out
        self.lowest = min(self.lowest, scale * 0.75)
        return self._infer(engine, frames, masks, scale * 0.75, tick)

    def _scaled(self, engine: Backend, frames: np.ndarray, masks: np.ndarray, scale: float, tick) -> np.ndarray:
        def call(pictures: np.ndarray, holes: np.ndarray) -> np.ndarray:
            self.summary.calls += 1
            self.summary.frames_inferred += len(pictures)
            with self._timed("inference"):
                return engine.inpaint(pictures, holes, tick)

        if scale >= 0.999:
            return call(frames, masks)
        h, w = masks.shape[1:]
        size = max(64, round(w * scale / 8) * 8), max(64, round(h * scale / 8) * 8)
        small = np.stack([cv2.resize(f, size, interpolation=cv2.INTER_AREA) for f in frames])
        hole = np.stack([cv2.resize(m.astype(np.float32), size, interpolation=cv2.INTER_AREA) > 0 for m in masks])
        filled = call(small, hole)
        out = frames.copy()
        for k in range(len(out)):
            large = cv2.resize(filled[k], (w, h), interpolation=cv2.INTER_CUBIC)
            out[k][masks[k]] = large[masks[k]]
        return out

    # -- one frame, quickly
    def _quick(self, pieces: list[Piece], ranges: list[tuple[int, int]]) -> Summary:
        s, i = self.summary, ranges[0][0]
        pieces = [p for p in pieces if p.active(i)]
        todo = [p for p in pieces if not p.ready[i] and not p.has_draft(i)]
        for n, piece in enumerate(todo):
            engine, device = self._load(piece)
            r = piece.region.rect
            sizing = engine.sizing(r.h, r.w, memory_budget(device, self.project.process.vram_limit_gb))
            lead = QUICK_LEAD if piece.temporal else 0
            lo, hi = max(0, i - lead), min(len(self.index), i + lead + 1)
            if lead:
                for a, b in self.found.scenes.unknown(lo, hi):
                    with self._timed("scan"):
                        self.found.scenes.record(a, scene_scores(self.reader, a, b, lambda f: None))
                cuts = self.found.scenes.cuts()
                lo, hi = max([lo, *(c for c in cuts if c <= i)]), min([hi, *(c for c in cuts if c > i)])
            window = Window(lo, hi)
            result, scale = self._infer_window(engine, piece, window, {}, (piece.sizing or {}).get(
                "scale", sizing.scale), lambda f, n=n: self.report("Checking this frame", (n + f) / len(todo)))
            tag, near = piece.surroundings(window)
            piece.drafts.write(window, i, [piece.region.extract(result[i - lo])], tag,
                               {"near": near, "scale": scale, "device": device, "area": piece.area.name,
                                **self._provenance(piece, window)})
            s.scale = min(s.scale, scale)
            s.log.append([piece.area.id, lo, hi])
            s.stand_ins += [{"area": piece.area.name, "area_id": piece.area.id, "window": [lo, hi], "requested": k,
                             "actual": near, "distance": abs(k - near), "reason": UNREAD, "made": "now"}
                            for k, near in sorted(self._stood[id(piece), window].items())]
        # What is shown without being made now says of itself whether another frame stood in when it was made:
        # a finished run, or a picture of an earlier check. The check of this frame is no better than they are.
        for piece in pieces:
            if piece in todo:
                continue
            for window, head in piece.said_of(i):
                s.stand_ins += [{"area": piece.area.name, "area_id": piece.area.id, "window": window, "requested": k,
                                 "actual": near, "distance": abs(k - near),
                                 "reason": head.get("stood_reason", "") or UNREAD, "made": "earlier"}
                                for k, near in head.get("stood_in", ())]
        s.frames_rendered, s.frames_reused = len(todo), len(pieces) - len(todo)
        s.message = "" if todo else "This frame was already finished."
        self.report("Checking this frame", 1.0)
        return s


def scene_scores(reader: FrameReader, start: int, stop: int, report: Callable[[float], None]) -> np.ndarray:
    """How different each frame of ``start..stop`` is from the one before it."""
    scores = np.zeros(stop - start, np.float32)
    for i, score in walk(reader, start, stop):
        scores[i - start] = score
        if i % 16 == 0:
            report((i - start) / (stop - start))
    return scores


def _first_use(engine: Backend, rect: Rect) -> bool:
    """Is this the first time this engine meets a crop of this size on this computer?"""
    seen = paths.home() / "gpu-kernels" / "sizes.txt"
    key = f"{engine.id} {rect.w}x{rect.h}"
    if seen.exists() and key in seen.read_text(encoding="utf-8").splitlines():
        return False
    seen.parent.mkdir(parents=True, exist_ok=True)
    with seen.open("a", encoding="utf-8") as f:
        f.write(key + "\n")
    return True


__all__ = ["Engines", "Job", "Summary", "runs_of", "scene_scores", "work_range"]
