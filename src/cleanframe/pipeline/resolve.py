"""Working out which finished results fit a project as it is now, and what is still missing.

The window uses this to show results and coverage, and the worker uses it to decide what to run, so they cannot
disagree. Nothing here starts an engine or imports PyTorch.

**What must match.** A *recipe* names everything about one crop of one area that decides its pixels: the video, the
engine and its weights, the crop, the pixels to invent, and the requested window length. Names, order, times of other
areas, export settings, the memory limit and the processor or graphics card are deliberately not part of it.

**Areas and each other.** Every area is reconstructed on its own, but any other area that reaches into its crop is
masked as well, so an engine never copies one unwanted thing into the place of another. For an area whose results exist:

* elsewhere in the picture, or at another time: no effect at all;
* inside the crop but apart: the existing result is kept, since the other area was only distant scenery to it;
* touching or overlapping: it matters, because the fill was continued from what is now being removed. Only the runs
  where both are active are made again. The old ones stay on disk and return if the other area goes away.

A locked area keeps its results in every case.
"""

from __future__ import annotations

import hashlib
import json
from bisect import bisect_right
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

from .. import paths
from ..backends.registry import BACKENDS
from ..masks import AreaSettings, MaskDocument, StaticMask
from ..masks.refine import _grow
from ..models import CATALOG
from .plan import Rect, Window, weight, windows_for
from .scenes import Scenes
from .shape import Region, ShapeCache, bits_digest
from .store import Damaged, Entry, Library, RunStore, named

ALGORITHM = 4  # Raise when the same inputs would give different pixels, so old results are not mixed with new ones.


def recipe_key(region: Region, settings: AreaSettings) -> str:
    engine = BACKENDS[settings.backend]
    weights = CATALOG[engine.model_id].identity if engine.model_id else ""
    key = {"algorithm": ALGORITHM, "engine": settings.backend, "weights": weights, "region": region.digest,
           "window": settings.window if engine.temporal else 0}
    return hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()[:20]


@dataclass(frozen=True, eq=False)
class Neighbour:
    """Another area that reaches into a crop."""

    name: str
    hole: np.ndarray  # Over the crop.
    digest: str
    start: int
    stop: int
    touching: bool

    def part(self, window: Window) -> tuple[int, int] | None:
        a, b = max(self.start, window.start), min(self.stop, window.stop)
        return (a, b) if a < b else None


@dataclass(eq=False)
class Piece:
    """One crop of one area, and the results found for it."""

    area: StaticMask  # Without its bitmap.
    settings: AreaSettings
    region: Region
    recipe: str
    store: RunStore
    drafts: RunStore
    neighbours: list[Neighbour]
    total: int
    paint: str = ""  # Identifies what was painted, before any settings.
    sizing: dict | None = None
    planned: dict | None = None  # The sizing as it was first chosen. ``sizing`` may have been lowered since.
    runs: dict[Window, Entry] = field(default_factory=dict)
    ready: np.ndarray = None  # Per frame of the video.
    quick: list[Entry] = field(default_factory=list)  # Quick checks of single frames. Never exported.
    damaged: list[Path] = field(default_factory=list)
    lost: list[tuple[int, int]] = field(default_factory=list)  # Frames that damaged files covered.
    blocked: dict[str, int] = field(default_factory=dict)  # Touching areas that old results did not know about.
    strict: bool = False  # Results for which another frame stood in for one that could not be read are not used.
    refused: list[tuple[int, int]] = field(default_factory=list)  # Frames of such results. They stay on disk.
    _starts: list[Window] = field(default_factory=list)

    @property
    def temporal(self) -> bool:
        return BACKENDS[self.settings.backend].temporal

    @property
    def count(self) -> int:
        """Pixels stored per frame."""
        return int(np.count_nonzero(self.region.used))

    def active(self, i: int) -> bool:
        return self.area.start <= i < self.area.stop

    def span(self, window: Window) -> tuple[int, int]:
        """The frames of a window that need pixels."""
        return max(window.start, self.area.start), min(window.stop, self.area.stop)

    def windows(self, start: int, stop: int, cuts: list[int]) -> list[Window]:
        """Every run that decides an active frame in ``start..stop``."""
        a, b = max(start, self.area.start), min(stop, self.area.stop)
        if a >= b or not self.sizing:
            return []
        return windows_for(a, b, self.sizing["window"], self.sizing["overlap"], cuts if self.temporal else [],
                           self.total)

    def surroundings(self, window: Window) -> tuple[str, list[dict]]:
        """Which other areas are masked in this window: a tag for the file name, and the list."""
        out = []
        for n in self.neighbours:
            if part := n.part(window):
                out.append({"mask": n.digest, "start": part[0], "stop": part[1]})
        out.sort(key=lambda d: (d["mask"], d["start"]))
        return hashlib.sha256(json.dumps(out).encode()).hexdigest()[:10] if out else "0", out

    def fits(self, store: RunStore, entry: Entry) -> bool:
        """Can this result be used now? Raises ``Damaged`` if that cannot be read."""
        first, last = self.span(entry.window)
        if store is self.drafts:
            first, last = entry.first, entry.last
        elif first >= last or entry.first > first or entry.last < last:
            return False
        if self.area.locked:
            return True
        needed = []
        for n in self.neighbours:
            if n.touching and max(n.start, first) < min(n.stop, last):
                needed.append((n, *n.part(entry.window)))
        if not needed:
            return True
        had = store.head(entry)["near"]
        missing = [n.name for n, a, b in needed
                   if not any(h["mask"] == n.digest and h["start"] <= a and h["stop"] >= b for h in had)]
        for name in missing:
            self.blocked[name] = self.blocked.get(name, 0) + 1
        return not missing

    def look_up(self, cuts: list[int], bad: set[Path] = frozenset()) -> None:
        """Find the usable results, and from them the frames that are finished."""
        self.ready = np.zeros(self.total, bool)
        self.blocked, self.lost, self.runs, self.refused = {}, [], {}, []
        recipe = self.store.recipe()
        self.sizing = recipe["sizing"] if recipe else self.sizing
        self.planned = recipe.get("planned") if recipe else self.planned
        entries, cut_short = self.store.entries()
        self.damaged = list(cut_short)
        self.lost = [_frames(p) for p in cut_short]
        if self.sizing:
            found: dict[Window, Entry] = {}
            exact: set[Window] = set()
            for entry in entries:  # Oldest first, so later ones win.
                first, last = self.span(entry.window)
                try:
                    if entry.path in bad:
                        raise Damaged(entry.path)
                    if first >= last or not self.fits(self.store, entry):
                        continue
                    if self.strict and entry.stood_in:
                        self.refused.append((entry.first, entry.last))
                        continue
                except Damaged:
                    self.damaged.append(entry.path)
                    self.lost.append((entry.first, entry.last))
                    continue
                same = (entry.first, entry.last) == (first, last) and entry.neighbours == self.surroundings(
                    entry.window)[0]
                if same or entry.window not in exact:
                    found[entry.window] = entry
                if same:
                    exact.add(entry.window)
            missing = np.zeros(self.total, bool)
            for a, b in _merge((w.start, w.stop) for w in found):
                for w in self.windows(a, b, cuts):
                    if w in found:
                        self.runs[w] = found[w]
                        self.ready[w.start : w.stop] = True
                    else:
                        missing[w.start : w.stop] = True
            self.ready &= ~missing
            self.ready[: self.area.start] = self.ready[self.area.stop :] = False
        self._starts = sorted(self.runs)
        self.quick = []
        for entry in self.drafts.entries()[0]:
            try:
                if self.fits(self.drafts, entry):
                    self.quick.append(entry)
            except Damaged:
                continue

    def pixels(self, i: int) -> np.ndarray | None:
        """What to blend in on frame ``i``, or None if it is not finished. Raises ``Damaged``."""
        if self.ready[i]:
            k = bisect_right(self._starts, Window(i, self.total + 1))
            over = [w for w in self._starts[max(0, k - 8) : k] if w.stop > i]
            if len(over) == 1:
                return self.store.read(self.runs[over[0]], i, self.count)
            total = share = 0.0
            for w in over:
                part = weight(w, self.sizing["overlap"], i)
                total = total + self.store.read(self.runs[w], i, self.count).astype(np.float32) * part
                share += part
            return np.rint(total / share).astype(np.uint8)
        for entry in reversed(self.quick):
            if entry.first <= i < entry.last:
                return self.drafts.read(entry, i, self.count)
        return None

    def has_draft(self, i: int) -> bool:
        return any(e.first <= i < e.last for e in self.quick)


def _frames(path: Path) -> tuple[int, int]:
    entry = named(path)
    return entry.first, entry.last


def _merge(spans) -> list[tuple[int, int]]:
    out: list[list[int]] = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def runs_of(flags: np.ndarray) -> list[tuple[int, int]]:
    """Stretches where a per-frame array is true."""
    edges = np.flatnonzero(np.diff(np.concatenate([[0], flags.astype(np.int8), [0]])))
    return [(int(a), int(b)) for a, b in edges.reshape(-1, 2)]


@dataclass(eq=False)
class AreaState:
    """How far one area is, for people."""

    id: str
    name: str
    enabled: bool
    start: int
    stop: int
    ready: np.ndarray
    recipes: list[str]
    looks: dict  # What its results were made from, to explain later changes.
    damaged: list[tuple[int, int]]
    blocked: list[str]  # Areas that newly touch it.
    changed: str = ""  # Why earlier results do not apply, in words. Empty if there were none.
    some: np.ndarray = None  # Where at least one of its places is ready. ``ready`` needs all of them.

    @property
    def needed(self) -> int:
        return self.stop - self.start

    @property
    def done(self) -> int:
        return int(np.count_nonzero(self.ready))


class Resolution:
    """A project matched against the results on disk, at one moment."""

    def __init__(self, document: MaskDocument | list[StaticMask], defaults: AreaSettings, total: int, fingerprint: str,
                 library: Library, shapes: ShapeCache, *, project_id: str = "",
                 bad: set[Path] = frozenset(), strict: bool = False) -> None:
        """``strict``: see ``Piece.strict``."""
        self.bad = bad  # Files that turned out to be damaged when they were read.
        self.total, self.library, self.fingerprint, self.project_id = total, library, fingerprint, project_id
        self.scenes = Scenes(library.video(fingerprint), total)
        layers = document.layers if isinstance(document, MaskDocument) else document
        size = next(((x.bitmap.shape[0]) for x in layers), 1080)
        made = []
        self.empty: list[str] = []  # Active areas that the settings shrink to nothing.
        for layer in layers:
            settings = layer.settings or defaults
            if layer.is_empty():
                continue
            shape = shapes.get(layer, settings, BACKENDS[settings.backend].context)
            if shape is not None:
                made.append((layer, settings, shape))
            elif layer.enabled:
                self.empty.append(layer.name)
        self.pieces: list[Piece] = []
        for layer, settings, shape in made:
            others = [(o, s) for o, _, s in made if o is not layer and o.enabled]
            for region in shape.regions:
                near = []
                margin = max(4, size // 270)
                around = None
                for other, its in others:
                    hole = its.clip(region.rect)
                    if hole is None:
                        continue
                    if around is None:
                        around = _grow(region.hole.astype(np.uint8), margin).astype(bool)
                    near.append(Neighbour(other.name, hole, bits_digest(hole), other.start, other.stop,
                                          bool((around & hole).any())))
                recipe = recipe_key(region, settings)
                drafts = RunStore(paths.temp_dir() / "quick" / fingerprint / recipe)
                light = StaticMask(layer.name, layer.start, layer.stop, layer.enabled, layer.visible, layer.locked,
                                   layer.settings, layer.id)
                self.pieces.append(Piece(light, settings, region, recipe, library.store(fingerprint, recipe), drafts,
                                         near, total, shapes.paint(layer), strict=strict))
        self.look_up()

    def look_up(self, pieces: list[Piece] | None = None) -> None:
        self.cuts = self.scenes.cuts()
        for piece in self.pieces if pieces is None else pieces:
            piece.look_up(self.cuts, self.bad)

    def active(self) -> list[Piece]:
        return [p for p in self.pieces if p.area.enabled]

    def stood_in(self, start: int = 0, stop: int | None = None) -> list[dict]:
        """Every frame in the results now in use for which another one stood in, as the results themselves say."""
        out = []
        for p in self.pieces:
            for window, entry in sorted(p.runs.items()):
                if entry.stood_in and window.start < (self.total if stop is None else stop) and start < window.stop:
                    try:
                        head = p.store.head(entry)
                    except Damaged:
                        continue
                    out += [{"area": p.area.name, "area_id": p.area.id, "window": [window.start, window.stop],
                             "requested": i, "actual": k, "distance": abs(i - k),
                             "reason": head.get("stood_reason", "")} for i, k in head.get("stood_in", ())]
        return out

    def recipes(self) -> set[str]:
        return {p.recipe for p in self.pieces}

    def areas(self) -> list[AreaState]:
        record = self.library.record(self.project_id)["areas"] if self.project_id else {}
        out: dict[str, AreaState] = {}
        for p in self.pieces:
            a = p.area
            state = out.get(a.id)
            if state is None:
                state = out[a.id] = AreaState(a.id, a.name, a.enabled, a.start, a.stop, p.ready.copy(), [],
                                              {"settings": asdict(p.settings), "paint": p.paint}, [], [],
                                              some=p.ready.copy())
            else:
                state.ready &= p.ready
                state.some |= p.ready
            state.recipes.append(p.recipe)
            state.damaged += p.lost
            state.blocked += [n for n in p.blocked if n not in state.blocked]
        for state in out.values():
            state.changed = _changed(state, record.get(state.id))
        return list(out.values())


def _changed(state: AreaState, before: dict | None) -> str:
    last = (before or {}).get("recipes", [])[-len(state.recipes) :]
    if not last or set(last) == set(state.recipes):
        return ""
    old, now = before.get("look", {}).get("settings", {}), state.looks["settings"]
    words = {"backend": "quality", "expand": "expansion", "feather": "edge softness", "context": "surroundings",
             "window": "frames at once"}
    different = [text for key, text in words.items() if old.get(key) != now[key]]
    if different and before.get("look", {}).get("paint") == state.looks["paint"]:
        return f"its {' and '.join(different)} changed"
    return "its paint and settings changed" if different else "its paint changed"


__all__ = ["ALGORITHM", "AreaState", "Piece", "Rect", "Resolution", "recipe_key", "runs_of"]
