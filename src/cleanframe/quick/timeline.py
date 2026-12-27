"""The timeline: which part of the time is visible, and what the mouse does there. ``canvas.py`` paints it."""

from __future__ import annotations

import math
from bisect import bisect_left
from dataclasses import dataclass, replace

import numpy as np
from PySide6.QtCore import Property, QObject, Qt, QTimer, Signal, Slot

from ..desk.targets import said
from ..desk.words import clock
from ..project import MARKER_KINDS, Marker
from .playback import full_clock

NEAR = 7  # Points within which something is caught.
STATES = ("Nothing to remove here", "Not cleaned yet", "Partly finished", "Finished")


class TimeView:
    """Seconds to points and back."""

    def __init__(self) -> None:
        self.begin, self.pps = 0.0, 0.0  # Points for each second; 0 shows everything.
        self.width, self.duration, self.frame = 100.0, 1.0, 0.04

    @property
    def least(self) -> float:
        return self.width / max(1e-3, self.duration)

    @property
    def most(self) -> float:
        """One frame is 160 points wide, or the whole video if that is even less."""
        return max(self.least, 160 / self.frame)

    @property
    def density(self) -> float:
        return min(self.most, max(self.least, self.pps))

    def at(self, seconds: float) -> float:
        return (seconds - self.begin) * self.density

    def time(self, x: float) -> float:
        return self.begin + x / self.density

    def end(self) -> float:
        return self.begin + self.width / self.density

    def settle(self) -> None:
        self.begin = max(0.0, min(self.begin, self.duration - self.width / self.density))

    def zoom(self, factor: float, x: float) -> None:
        """What is at ``x`` stays there."""
        there = self.time(x)
        self.pps = min(self.most, max(self.least, self.density * factor))
        self.begin = there - x / self.density
        self.settle()

    def show(self, a: float, b: float, room: float = 0.06) -> None:
        span = max(self.frame, b - a) * (1 + 2 * room)
        self.pps = self.width / span
        self.begin = (a + b) / 2 - self.width / self.density / 2
        self.settle()

    def fit(self) -> None:
        self.begin = self.pps = 0.0

    def scroll(self, points: float) -> None:
        self.begin += points / self.density
        self.settle()

    def follow(self, seconds: float, centered: bool = False) -> bool:
        """Keep a moment in view. Returns whether the view moved."""
        x, before = self.at(seconds), self.begin
        if centered:
            self.begin = seconds - self.width / self.density / 2
        elif x > self.width * 0.97 or x < 0:
            self.begin = seconds - self.width * 0.08 / self.density
        self.settle()
        return self.begin != before

    @property
    def level(self) -> float:
        """0 shows everything, 1 is the closest."""
        span = math.log(self.most / self.least)
        return math.log(self.density / self.least) / span if span > 0 else 0.0

    def set_level(self, level: float, x: float) -> None:
        self.zoom(self.least * (self.most / self.least) ** min(1.0, max(0.0, level)) / self.density, x)


STEPS = (0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200)


def ruler(view: TimeView, times: np.ndarray) -> list[tuple[float, bool, str]]:
    """Ticks as (x, whether it is a large one, its label). Labels never touch each other."""
    if len(times) < 2:
        return []
    n, wide = len(times) - 1, view.frame * view.density
    out: list[tuple[float, bool, str]] = []
    if wide >= 14:  # Frames can be told apart, so count them. Their places come from the video's own times.
        every = next((k for k in (1, 2, 5, 10, 20, 50) if k * wide >= 78), 100)
        first = max(0, int(np.searchsorted(times, view.begin)) - every)
        last = min(n, int(np.searchsorted(times, view.end())) + 1)
        right = -1e9
        for i in range(first, last):
            x = view.at(times[i])
            large = i % every == 0 and x - right >= 70
            if large:
                right = x
            out.append((x, large, f"{full_clock(times[i])[-9:].lstrip('0:') or '0'}  f{i + 1}" if large else ""))
        return out
    hours = view.duration >= 3600
    room = 84 if hours else 66
    step = next((s for s in STEPS if s * view.density >= room), STEPS[-1] * 2)
    parts = next(p for p in (10, 6, 5, 4, 3, 2, 1) if step * view.density / p >= 7 and (step / p) in _nice(step, p))
    small = step / parts
    k = math.floor(view.begin / small)
    while (t := k * small) <= min(view.end(), view.duration) + 1e-9:
        large = k % parts == 0
        out.append((view.at(t), large, _label(t, step, hours) if large else ""))
        k += 1
    return out


def _nice(step: float, parts: int) -> tuple:
    """Only divide into parts that people count in."""
    return (step / parts,) if parts == 1 or step < 1 or step / parts in STEPS else ()


def _label(t: float, step: float, hours: bool) -> str:
    ms = round(t * 1000)
    h, m, s = ms // 3600000, ms // 60000 % 60, ms // 1000 % 60
    text = f"{h}:{m:02d}:{s:02d}" if hours else f"{m}:{s:02d}"
    return text + (f".{ms % 1000 // 10:02d}" if step < 1 else "")


@dataclass(frozen=True)
class Lanes:
    """Where everything is from top to bottom, for one height."""

    ruler: float
    flags: float  # Markers and the loop range, below the ruler.
    film: float
    film_high: float
    cover: float
    cover_high: float
    wave: float
    wave_high: float  # 0 without a waveform.
    tracks: float
    row: float
    bottom: float

    @classmethod
    def fit(cls, height: float, rows: int, compact: bool, wave: float = 0.0) -> Lanes:
        """``wave``: how high the waveform should be. The film and one area always keep some room."""
        ruler, flags, cover, row = (18, 13, 7, 20) if compact else (22, 16, 9, 26)
        top = ruler + flags
        free = height - top - cover - 6
        wave = min(wave, free - row - (24.0 if compact else 34.0), 20.0 if compact else 160.0)
        wave = max(0.0, wave) if wave >= 12 else 0.0
        free -= wave
        # The film takes what the tracks leave, within limits.
        high = min(104.0 if height < 300 else 160.0, max(26.0 if compact else 34.0, free - min(rows, 4) * row))
        if free - high < row:
            high = max(0.0, free - row)
        below = top + high + cover + 6
        return cls(ruler, top, top, high, top + high + 2, cover - 2, below, wave, below + wave, row, height)


class Timeline(QObject):
    changed = Signal()  # The visible part of the time.
    canvas_changed = Signal()  # Something to paint.
    markersChanged = Signal()  # noqa: N815
    hovered = Signal()

    def __init__(self, studio) -> None:
        super().__init__()
        self.s = studio
        self.view = TimeView()
        self.times = np.zeros(1)
        self.height, self.rows_up = 200.0, 0.0  # How far the tracks are scrolled.
        self.hover_x: float | None = None
        self.hover_y = 0.0
        self.caught: int | None = None  # The frame that something snapped to.
        self.drag: dict | None = None
        self.collapsed = False
        self._film = QTimer(self, singleShot=True, interval=25, timeout=self._ask_film)
        self.changed.connect(self.canvas_changed)
        self.changed.connect(self.headChanged)
        self.changed.connect(self._film.start)
        self.changed.connect(self._ask_waves)
        self._tiles: list = []

    def open(self) -> None:
        index = self.s.index
        v = self.view = TimeView()
        if index is not None and len(index):
            ticks = np.append(index.pts - index.pts[0], index.pts[-1] - index.pts[0] + index.last_duration)
            self.times = ticks.astype(np.float64) * float(index.time_base)
            v.duration, v.frame = max(1e-3, float(self.times[-1])), max(1e-4, float(np.median(np.diff(self.times))))
        else:
            self.times = np.zeros(1)
        v.width = self._width
        self.rows_up, self.hover_x, self.drag, self.caught = 0.0, None, None, None
        self.changed.emit()
        self.markersChanged.emit()

    _width = 100.0

    @Slot(float, float)
    def resize(self, width: float, height: float) -> None:
        wider, self.height = max(10.0, width) != self._width, height
        self._width = self.view.width = max(10.0, width)
        self.view.settle()
        if wider:
            self.changed.emit()
        else:  # Another height shows the same time.
            self.canvas_changed.emit()
            self._film.start()

    # -- converting
    def frames(self) -> int:
        return len(self.times) - 1

    def x(self, frame: int) -> float:
        return self.view.at(float(self.times[min(max(0, frame), len(self.times) - 1)]))

    def frame_at(self, x: float) -> int:
        """The frame that is on screen at this moment."""
        i = int(np.searchsorted(self.times, self.view.time(x) + 1e-9, side="right")) - 1
        return min(max(0, i), max(0, self.frames() - 1))

    def edge_at(self, x: float) -> int:
        """The nearest place between two frames."""
        t = self.view.time(x)
        i = int(np.searchsorted(self.times, t))
        if i > 0 and (i >= len(self.times) or t - self.times[i - 1] < self.times[i] - t):
            i -= 1
        return min(max(0, i), self.frames())

    def layers(self) -> list:
        """The areas that have a row now, as (number, area)."""
        doc = self.s.edit.document
        if doc is None:
            return []
        rows = list(enumerate(doc.layers))
        return [rows[doc.current]] if self.collapsed or self.compact() else rows

    def compact(self) -> bool:
        return self.height < 150

    def lanes(self) -> Lanes:
        p = self.s.prefs
        wave = p.get("wave_height") if p.get("wave") and self.s.hearing.track is not None else 0.0
        return Lanes.fit(self.height, len(self.layers()), self.compact(), wave)

    # -- moving around
    @Slot(float, float)
    def zoomBy(self, factor: float, x: float = -1.0) -> None:  # noqa: N802
        """Around ``x``, or the playhead if that is visible."""
        if x < 0:
            head = self.view.at(self.s.play._time())
            x = head if 0 <= head <= self.view.width else self.view.width / 2
        self.view.zoom(factor, x)
        self.changed.emit()

    @Slot()
    def fit(self) -> None:
        self.view.fit()
        self.changed.emit()

    @Slot(str)
    def zoomTo(self, what: str) -> None:  # noqa: N802
        """``area``, ``preview``, ``loop``, ``part`` or ``frames``."""
        if not self.frames():
            return
        layer = self.s.edit.document.layer
        preview = self.s.work.here() or (self.s.work.previews[-1] if self.s.work.previews else None)
        span = {"area": (layer.start, layer.stop), "preview": preview, "loop": self.s.loop,
                "part": self.s.part or (0, self.frames()),
                "frames": (max(0, self.s.play.position - 5), min(self.frames(), self.s.play.position + 6))}[what]
        if span is None:
            return self.s.say(f"There is no {'loop range' if what == 'loop' else 'preview'} yet.")
        return self.show(span)

    def show(self, span: tuple[int, int]) -> None:
        self.view.show(float(self.times[span[0]]), float(self.times[span[1]]))
        self.changed.emit()

    def scroll(self, points: float) -> None:
        self.view.scroll(points)
        self.changed.emit()

    @Slot(float, float, float, float, int)
    def wheel(self, x: float, y: float, dx: float, dy: float, modifiers: int) -> None:
        """Steps of the wheel. Ctrl zooms, Shift moves in time. Without either: areas up and down if they do not all
        fit, otherwise time."""
        if modifiers & Qt.KeyboardModifier.ControlModifier.value:
            self.view.zoom(1.25 ** (dy or dx), x)
            return self.changed.emit()
        lanes = self.lanes()
        room = len(self.layers()) * lanes.row - (lanes.bottom - lanes.tracks)
        if y >= lanes.tracks and room > 0 and not modifiers and not dx:
            self.rows_up = min(room, max(0.0, self.rows_up - dy * lanes.row))
            return self.changed.emit()
        return self.scroll(-(dx or dy) * self.view.width * 0.1)

    def follow(self) -> None:
        """The playhead moved."""
        p = self.s.prefs
        t = self.s.play._time()
        if self.drag:
            return
        playing = self.s.play.playing
        if (playing and p.get("follow")) or (not playing and not 0 <= self.view.at(t) <= self.view.width):
            if self.view.follow(t, p.get("centered")):
                self.changed.emit()
        elif p.get("centered") and self.view.follow(t, True):
            self.changed.emit()

    # -- pictures
    def tiles(self) -> list[tuple[int, int, int]]:
        """The film as (first frame, frame after the last, frame that is shown). Each covers a fixed number of frames,
        always a power of two, so that pictures are used again when zooming."""
        info, high = self.s.info, self.lanes().film_high
        if info is None or high < 8:
            return []
        w, h = info.display_size
        wide, one = high * w / h, self.view.frame * self.view.density
        size = max(1, 2 ** math.floor(math.log2(max(1.0, wide / one))))
        keys, out = self.s.index.keys, []
        for a in range(self.frame_at(0) // size * size, self.frame_at(self.view.width) + 1, size):
            b = min(a + size, self.frames())
            # Any frame of the stretch will do, so take one that can be read without the ones before it.
            k = int(np.searchsorted(keys, a))
            out.append((a, b, int(keys[k]) if k < len(keys) and keys[k] < b else a))
        return out

    def _ask_film(self) -> None:
        shown = [t[2] for t in self.tiles()]
        if not shown:
            return
        spread = [f for step in (8, 4, 2, 1) for f in shown[::step]]  # A rough film first, then the rest.
        size = max(1, shown[1] - shown[0]) if len(shown) > 1 else 1
        around = [f for k in range(1, 9) for f in (shown[-1] + k * size, shown[0] - k * size)
                  if 0 <= f < self.frames()]
        first = [self.hover_frame()] if self.hover_shown() else []
        self.s.film.want(list(dict.fromkeys([*first, *spread, *around])))

    def _ask_waves(self) -> None:
        self.s.waves.want(self.view.begin, self.view.end())

    # -- the mouse
    def snap(self, frame: int, off: bool = False, besides: tuple = ()) -> int:
        """The frame, or something close to it: the playhead, markers, scene cuts, ends of areas, previews and the
        loop."""
        self.caught = None
        if off or not self.s.prefs.get("snap"):
            return frame
        doc = self.s.edit.document
        places = {0, self.frames(), self.s.play.position, *(m.frame for m in doc.markers),
                  *(p for x in doc.layers for p in (x.start, x.stop)), *(p for r in self.s.work.previews for p in r),
                  *(self.s.loop or ()), *(self.s.part or ())}
        if self.s.prefs.get("scenes"):
            k = bisect_left(self.s.cuts.cuts, frame)
            places.update(self.s.cuts.cuts[max(0, k - 1) : k + 1])
        places -= set(besides)
        x = self.x(frame)
        near = min(places, key=lambda p: abs(self.x(p) - x), default=None)
        if near is not None and abs(self.x(near) - x) <= NEAR:
            self.caught = near
            return near
        return frame

    def hit(self, x: float, y: float) -> dict:
        """What is under the mouse: ``ruler``, ``marker``, ``loop``, ``part`` of the export, ``film`` or
        ``area``, with its part."""
        lanes, doc = self.lanes(), self.s.edit.document
        if doc is None or not self.frames():
            return {"kind": ""}
        if y < lanes.film:
            for m in reversed(doc.markers):
                if y >= lanes.ruler - 2 and -4 <= x - self.x(m.frame) <= 9:
                    return {"kind": "marker", "id": m.id}
            if self.s.loop and y >= lanes.ruler - 2:
                a, b = self.x(self.s.loop[0]), self.x(self.s.loop[1])
                part = "start" if abs(x - a) <= NEAR else "stop" if abs(x - b) <= NEAR else \
                    "body" if a < x < b else ""
                if part:
                    return {"kind": "loop", "part": part}
            if self.s.part and y < lanes.ruler:
                near = min((abs(x - self.x(f) - side), part) for f, part, side in
                           ((self.s.part[0], "start", -3), (self.s.part[1], "stop", 3)))
                if near[0] <= NEAR:
                    return {"kind": "part", "part": near[1]}
            return {"kind": "ruler"}
        if y >= lanes.tracks:
            row = int((y - lanes.tracks + self.rows_up) // lanes.row)
            rows = self.layers()
            if row < len(rows):
                n, layer = rows[row]
                a, b = self.x(layer.start), self.x(layer.stop)
                grip = min(NEAR, max(3.0, (b - a) / 4))
                part = "start" if abs(x - a) <= grip else "stop" if abs(x - b) <= grip else \
                    "body" if a < x < b else ""
                return {"kind": "area", "index": n, "part": part, "locked": layer.locked}
            return {"kind": "empty"}
        return {"kind": "film"}

    @Slot(float, float, int, int)
    def press(self, x: float, y: float, button: int, modifiers: int) -> None:
        hit = self.hit(x, y)
        self.drag = None
        if not hit["kind"]:
            return
        shift = bool(modifiers & Qt.KeyboardModifier.ShiftModifier.value)
        if button == Qt.MouseButton.MiddleButton.value:
            self.drag = {"what": "pan", "x": x}
        elif shift and hit["kind"] in ("ruler", "film", "loop"):
            self.drag = {"what": "new loop", "from": self.snap(self.edge_at(x))}
        elif hit["kind"] in ("ruler", "film", "empty"):
            self.drag = {"what": "seek"}
            self.s.play.seek(self.frame_at(x))
        elif hit["kind"] == "marker":
            marker = next(m for m in self.s.edit.document.markers if m.id == hit["id"])
            self.drag = {"what": "marker", "id": marker.id, "x": x, "moved": False}
            self.s.play.seek(marker.frame)
        elif hit["kind"] in ("loop", "part"):
            self.drag = {"what": f"{hit['kind']} {hit['part']}",
                         "was": self.s.loop if hit["kind"] == "loop" else self.s.part,
                         "from": self.edge_at(x), "moved": False, "x": x}
        else:
            doc = self.s.edit.document
            self.s.edit.select(hit["index"])
            layer = doc.layers[hit["index"]]
            whole = layer.start == 0 and layer.stop == self.frames()
            part = hit["part"]
            if layer.locked and part:
                part = ""
            if part == "body" and whole:  # It cannot go anywhere.
                part = ""
            self.drag = {"what": f"area {part}" if part else "seek", "was": (layer.start, layer.stop), "x": x,
                         "from": self.edge_at(x), "moved": False}
            if not part:
                self.s.play.seek(self.frame_at(x))
        self._hover(x, y)

    @Slot(float, float, int)
    def move(self, x: float, y: float, modifiers: int) -> None:
        d = self.drag
        if d is None:
            return self._hover(x, y)
        free = bool(modifiers & Qt.KeyboardModifier.AltModifier.value)
        what = d["what"]
        if what == "pan":
            self.scroll(d["x"] - x)
            d["x"] = x
        elif what == "seek":
            self.s.play.seek(self.frame_at(x))
            self._at_border(x)
        elif what == "new loop":
            a, b = sorted((d["from"], self.snap(self.edge_at(x), free)))
            if b > a:
                self.set_loop((a, b))
        elif not d["moved"] and abs(x - d["x"]) < 3:
            return None  # A click with an unsteady hand.
        elif what == "marker":
            self._drag_marker(d, self.snap(self.frame_at(x), free, (self._marker(d["id"]).frame,)))
        elif what.startswith("loop"):
            self.set_loop(self._pulled(d, x, free, what[5:]))
            d["moved"] = True
        elif what.startswith("part"):
            self.set_part(self._pulled(d, x, free, what[5:]))
            d["moved"] = True
        else:
            doc = self.s.edit.document
            a, b = self._pulled(d, x, free, what[5:])
            if (a, b) != (doc.layer.start, doc.layer.stop):
                if not d["moved"]:
                    doc.checkpoint()
                    d["moved"] = True
                doc.set_range(a, b)
                self.s.edit.refresh()
                self.canvas_changed.emit()
        self._hover(x, y)
        return None

    def _pulled(self, d: dict, x: float, free: bool, part: str) -> tuple[int, int]:
        """A range with one end or all of it moved to where the mouse is."""
        a, b = d["was"]
        if part == "start":
            return min(self.snap(self.edge_at(x), free, d["was"]), b - 1), b
        if part == "stop":
            return a, max(a + 1, self.snap(self.edge_at(x), free, d["was"]))
        by = self.edge_at(x) - d["from"]
        start = self.snap(min(max(0, a + by), self.frames() - (b - a)), free, d["was"])
        if self.caught is None:  # Perhaps the other end is close to something.
            stop = self.snap(a + by + b - a, free, d["was"])
            start = stop - (b - a) if self.caught is not None else start
        start = min(max(0, start), self.frames() - (b - a))
        return start, start + b - a

    def _at_border(self, x: float) -> None:
        """Scrubbing beyond the visible part moves it along."""
        if x < 0 or x > self.view.width:
            self.scroll(x if x < 0 else x - self.view.width)

    @Slot(float, float)
    def release(self, x: float, y: float) -> None:
        d, self.drag, self.caught = self.drag, None, None
        if d and d["what"].startswith("area"):
            if d["moved"]:
                self.s.edit.edited(paint=False)
            else:
                self.s.play.seek(self.frame_at(x))
        elif d and d["what"].startswith("loop") and not d["moved"]:
            self.s.play.seek(self.frame_at(x))
        elif d and d["what"].startswith("part"):
            if d["moved"]:
                self.s.touch()
                self.s.play.restart()
        elif d and (d["what"] == "new loop" or d["what"].startswith("loop")):
            self.s.touch()
            self.s.play.restart()
        self.canvas_changed.emit()
        self.hovered.emit()

    @Slot(float, float)
    def doubleClick(self, x: float, y: float) -> None:  # noqa: N802
        kind = self.hit(x, y)
        if kind["kind"] == "ruler":
            self.fit()
        elif kind["kind"] == "area":
            self.zoomTo("area")
        elif kind["kind"] == "loop":
            self.zoomTo("loop")
        elif kind["kind"] == "part":
            self.zoomTo("part")
        elif kind["kind"] == "marker":
            self.s.markerWanted.emit(kind["id"])

    @Slot(float, float, result=str)
    def cursor(self, x: float, y: float) -> str:
        hit = self.hit(x, y)
        if self.drag and self.drag["what"] == "pan":
            return "closed hand"
        if hit["kind"] in ("area", "loop", "part") and not hit.get("locked"):
            if hit["part"] in ("start", "stop"):
                return "horizontal"
            layer = self.s.edit.document.layers[hit["index"]] if hit["kind"] == "area" else None
            if hit["part"] == "body" and (layer is None or (layer.start, layer.stop) != (0, self.frames())):
                return "open hand"
        return "pointing" if hit["kind"] == "marker" else "arrow"

    # -- a look at another moment
    def _hover(self, x: float | None, y: float = 0.0) -> None:
        self.hover_x, self.hover_y = x, y
        self.hovered.emit()
        if self.hover_shown():
            self._film.start()

    @Slot()
    def leave(self) -> None:
        if not self.drag:
            self._hover(None)

    def hover_frame(self) -> int:
        return self.frame_at(self.hover_x) if self.hover_x is not None else 0

    def hover_shown(self) -> bool:
        busy = self.drag and self.drag["what"] != "seek"
        return bool(self.hover_x is not None and self.s.prefs.get("hover") and self.frames() and not busy
                    and 0 <= self.hover_x <= self.view.width and self.hover_y < self.lanes().tracks)

    def hover_about(self) -> str:
        """The state of the frame under the mouse in words."""
        if self.hover_x is None or not self.frames():
            return ""
        i, found, lines = self.hover_frame(), self.s.work.found, []
        if found.overall is not None and i < len(found.overall):
            lines.append(STATES[int(found.overall[i])])
        for layer in self.s.edit.document.layers:
            state = found.areas.get(layer.id)
            if layer.enabled and state is not None and layer.start <= i < layer.stop and len(found.areas) > 1:
                level = "finished" if state.ready[i] else "partly finished" if state.some[i] else "not cleaned"
                lines.append(f"{layer.name}: {level}")
        for m in self.s.edit.document.markers:
            if m.frame == i:
                lines.append(self.title_of(m) + (f": {m.note}" if m.note else ""))
        if self.s.prefs.get("scenes") and i in self.s.cuts.cuts:
            lines.append("A new scene begins here")
        return "\n".join(lines[:6])

    # -- markers
    def _marker(self, key: str) -> Marker | None:
        return next((m for m in self.s.edit.document.markers if m.id == key), None)

    @staticmethod
    def title_of(m: Marker) -> str:
        return m.name or (MARKER_KINDS[m.kind][0] if m.kind in MARKER_KINDS else "Marker")

    @staticmethod
    def color_of(m: Marker) -> str:
        return m.color or (MARKER_KINDS[m.kind][1] if m.kind in MARKER_KINDS else "#B7C0CC")

    def _set_markers(self, markers, record: bool = True) -> None:
        doc = self.s.edit.document
        if record:
            doc.checkpoint()
        doc.markers = tuple(sorted(markers, key=lambda m: m.frame))
        self.s.touch()
        self.markersChanged.emit()
        self.canvas_changed.emit()
        self.s.edit.changed.emit()  # Undo is possible now.

    @Slot(str, result=str)
    def addMarker(self, kind: str = "", at: int | None = None) -> str:  # noqa: N802
        """At the playhead, or at ``at``. Returns its id, or that of the one that is already there."""
        doc = self.s.edit.document
        if doc is None:
            return ""
        at = self.s.play.position if at is None else at
        here = next((m for m in doc.markers if m.frame == at), None)
        if here:
            if kind and kind != here.kind:
                self.editMarker(here.id, here.name, here.note, kind, here.color)
            return here.id
        new = Marker(at, kind=kind if kind in MARKER_KINDS else "")
        self._set_markers([*doc.markers, new])
        return new.id

    @Slot(str, str, str, str, str)
    def editMarker(self, key: str, name: str, note: str, kind: str, color: str) -> None:  # noqa: N802
        old = self._marker(key)
        if old:
            new = replace(old, name=" ".join(name.split())[:80], note=note.strip()[:2000], kind=kind, color=color)
            if new != old:
                self._set_markers([new if m.id == key else m for m in self.s.edit.document.markers])

    @Slot(str)
    def deleteMarker(self, key: str) -> None:  # noqa: N802
        if self._marker(key):
            self._set_markers([m for m in self.s.edit.document.markers if m.id != key])

    @Slot(str, int)
    def moveMarker(self, key: str, frame: int) -> None:  # noqa: N802
        old = self._marker(key)
        if old and 0 <= frame < self.frames() and frame != old.frame:
            self._set_markers([replace(m, frame=frame) if m.id == key else m
                               for m in self.s.edit.document.markers])

    def _drag_marker(self, d: dict, frame: int) -> None:
        frame = min(frame, self.frames() - 1)
        if frame != self._marker(d["id"]).frame:
            self._set_markers([replace(m, frame=frame) if m.id == d["id"] else m
                               for m in self.s.edit.document.markers], record=not d["moved"])
            d["moved"] = True

    def _marker_list(self) -> list[dict]:
        doc = self.s.edit.document
        return [{"id": m.id, "frame": m.frame, "time": clock(float(self.times[min(m.frame, self.frames())])),
                 "title": self.title_of(m), "name": m.name, "note": m.note, "kind": m.kind, "color": m.color,
                 "tint": self.color_of(m)} for m in (doc.markers if doc else ())]

    # -- the loop range
    def set_loop(self, loop: tuple[int, int] | None) -> None:
        if loop:
            a, b = min(max(0, loop[0]), self.frames() - 1), loop[1]
            loop = a, min(max(a + 1, b), self.frames())
            if self.s.prefs.get("loop") != "custom":
                self.s.prefs.set("loop", "custom")
                self.s.play.stateChanged.emit()
        if loop != self.s.loop:
            self.s.loop = loop
            self.canvas_changed.emit()
            self.markersChanged.emit()

    def loop_around(self) -> None:
        """Something to start with: the preview here, or two seconds each way."""
        here = self.s.work.here()
        if not here:
            t = self.s.play._time()
            here = self.s.index.at_time(max(0.0, t - 2)), self.s.index.at_time(t + 2) + 1
        self.set_loop(here)
        self.s.touch()

    @Slot(str)
    def loopHere(self, what: str, at: int | None = None) -> None:  # noqa: N802
        """``start``, ``stop``, ``area``, ``preview`` or ``off``."""
        doc, here = self.s.edit.document, self.s.play.position if at is None else at
        if doc is None:
            return
        old = self.s.loop or (0, self.frames())
        if what == "off":
            self.set_loop(None)
            if self.s.prefs.get("loop") == "custom":
                self.s.play.setLoop("off")
        elif what == "start":
            self.set_loop((here, old[1] if old[1] > here else self.frames()))
        elif what == "stop":
            self.set_loop((old[0] if old[0] <= here else 0, here + 1))
        elif what == "area":
            self.set_loop((doc.layer.start, doc.layer.stop))
        elif (r := self.s.work.here()) is None:
            return self.s.say("Move the playhead into a preview first.")
        else:
            self.set_loop(r)
        self.s.touch()
        self.s.play.restart()

    # -- what an export contains
    def set_part(self, part: tuple[int, int] | None) -> None:
        """None, or everything, is the whole video."""
        if part:
            a = min(max(0, part[0]), self.frames() - 1)
            part = a, min(max(a + 1, part[1]), self.frames())
            part = None if part == (0, self.frames()) else part
        if part != self.s.part:
            self.s.part = part
            self.canvas_changed.emit()
            self.markersChanged.emit()

    def between_markers(self, at: int | None = None) -> tuple[int, int] | None:
        """From the last marker at or before the playhead to the next one after it."""
        doc, at = self.s.edit.document, self.s.play.position if at is None else at
        frames = [m.frame for m in doc.markers] if doc else []
        before, after = [f for f in frames if f <= at], [f for f in frames if f > at]
        return (max(before), min(after)) if before and after else None

    @Slot(str)
    def partHere(self, what: str, at: int | None = None) -> None:  # noqa: N802
        """Set the export range from ``start`` or ``stop`` at the playhead, ``area``, ``preview``, ``loop``,
        ``markers``, or ``off`` for the whole video."""
        doc, here, n = self.s.edit.document, self.s.play.position if at is None else at, self.frames()
        if doc is None:
            return
        old = self.s.part or (0, n)
        new = {"off": lambda: (0, n), "start": lambda: (here, old[1] if old[1] > here else n),
               "stop": lambda: (old[0] if old[0] <= here else 0, here + 1),
               "area": lambda: (doc.layer.start, doc.layer.stop), "preview": self.s.work.here,
               "loop": lambda: self.s.loop, "markers": self.between_markers}[what]()
        if new is None:
            return self.s.say({"preview": "Move the playhead into a preview first.",
                               "loop": "There is no loop range yet.",
                               "markers": "Move the playhead between two markers first."}[what])
        return self.take_part(new)

    def take_part(self, new: tuple[int, int]) -> None:
        self.set_part(new)
        self.s.touch()
        self.s.play.restart()
        if self.s.part:
            self.s.say(f"An export now contains only {self._part_text()}.", action="part.off",
                       button="Entire video")
        else:
            self.s.say("An export contains the entire video.")

    def _part_text(self) -> str:
        part = self.s.part
        return "" if not part or not self.frames() else said(float(self.times[part[0]]), float(self.times[part[1]]),
                                                             part[1] - part[0])

    # -- the scene under the playhead
    def scene_here(self) -> tuple[int, int] | None:
        """None if it is not known, or if it is the whole video."""
        if not self.frames() or not len(self.s.cuts.known):
            return None
        a, b, whole = self.s.cuts.scene(self.s.play.position)
        return (a, b) if whole and b - a < self.frames() else None

    def with_scene(self, what: str) -> None:
        """``preview``, ``loop``, ``part`` or ``area``."""
        if scene := self.scene_here():
            self.s.spot_.spans = {"scene": scene}
            self.s.spot_.span("scene", what)

    @Slot()
    def toggleTracks(self) -> None:  # noqa: N802
        self.collapsed = not self.collapsed
        self.rows_up = 0.0
        self.changed.emit()

    # -- for QML
    def _lanes(self) -> dict:
        lanes = self.lanes()
        return {"ruler": lanes.ruler, "flags": lanes.flags - lanes.ruler, "film": lanes.film, "high": lanes.film_high,
                "cover": lanes.cover, "wave": lanes.wave, "waveHigh": lanes.wave_high, "tracks": lanes.tracks,
                "row": lanes.row, "up": self.rows_up,
                "rows": len(self.layers()), "single": self.collapsed or self.compact()}

    def _set_level(self, level: float) -> None:
        head = self.view.at(self.s.play._time())
        self.view.set_level(level, head if 0 <= head <= self.view.width else self.view.width / 2)
        self.changed.emit()

    headChanged = Signal()  # noqa: N815
    head = Property(float, lambda s: s.view.at(s.s.play._time()), notify=headChanged)
    renderChanged = Signal()  # noqa: N815

    @Slot(int, result=float)
    def place(self, frame: int) -> float:
        return self.x(frame)

    # Where the render is. It moves on its own, so its place is worked out again whenever the view changes.
    def _render(self) -> dict:
        now = self.s.work.render()
        doc = self.s.edit.document
        row = next((n for n, x in enumerate(doc.layers) if now and x.id == now[0]), -1) if doc else -1
        return {"row": row, "name": now[1].split("  ·  ")[0] if row >= 0 else ""}

    render = Property("QVariantMap", _render, notify=renderChanged)
    renderAt = Property(int, lambda s: s.s.work.render_at(), notify=renderChanged)  # noqa: N815
    layout = Property("QVariantMap", _lanes, notify=canvas_changed)
    level = Property(float, lambda s: s.view.level, _set_level, notify=changed)
    begin = Property(float, lambda s: s.view.begin / max(1e-6, s.view.duration), notify=changed)
    share = Property(float, lambda s: s.view.width / s.view.density / max(1e-6, s.view.duration), notify=changed)
    seen = Property(str, lambda s: f"{clock(s.view.begin)} – {clock(min(s.view.duration, s.view.end()))}",
                    notify=changed)
    headShare = Property(float, lambda s: s.s.play._time() / max(1e-6, s.view.duration),  # noqa: N815
                         notify=headChanged)
    markers = Property("QVariantList", _marker_list, notify=markersChanged)
    kinds = Property("QVariantList", lambda _s: [{"id": k, "name": n, "color": c}
                                                 for k, (n, c) in MARKER_KINDS.items()], constant=True)
    loopText = Property(str, lambda s: "" if not s.s.loop else  # noqa: N815
                        f"{clock(float(s.times[s.s.loop[0]]))} to {clock(float(s.times[s.s.loop[1]]))}",
                        notify=markersChanged)
    partText = Property(str, _part_text, notify=markersChanged)  # noqa: N815
    hoverOn = Property(bool, hover_shown, notify=hovered)  # noqa: N815
    hoverX = Property(float, lambda s: s.hover_x if s.hover_x is not None else -1.0, notify=hovered)  # noqa: N815
    hoverFrame = Property(int, hover_frame, notify=hovered)  # noqa: N815
    hoverTime = Property(str, lambda s: full_clock(float(s.times[s.hover_frame()])), notify=hovered)  # noqa: N815
    hoverAbout = Property(str, hover_about, notify=hovered)  # noqa: N815
    snapX = Property(float, lambda s: s.x(s.caught) if s.caught is not None else -1.0, notify=hovered)  # noqa: N815

    @Slot(float)
    def scrollTo(self, begin: float) -> None:  # noqa: N802
        """``begin`` as a share of the whole."""
        self.view.begin = begin * self.view.duration
        self.view.settle()
        self.changed.emit()

    @Slot(float, float)
    def spread(self, begin: float, end: float) -> None:
        """Show exactly this, as shares of the whole."""
        v = self.view
        v.pps = v.width / max(1e-6, (end - begin) * v.duration)
        v.begin = begin * v.duration
        v.settle()
        self.changed.emit()

    @Slot(int, result=float)
    def shareOf(self, frame: int) -> float:  # noqa: N802
        return float(self.times[min(max(0, frame), len(self.times) - 1)]) / max(1e-6, self.view.duration)
