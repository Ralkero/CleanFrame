"""What the Qt Quick window shows and does. Media, masks, results and jobs are CleanFrame's own Python code."""

from __future__ import annotations

import logging
import tempfile
import threading
import time
from collections import OrderedDict, deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import Property, QAbstractListModel, QModelIndex, QObject, Qt, QThread, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QImage
from PySide6.QtQuick import QQuickImageProvider

from cleanframe.errors import CleanFrameError
from cleanframe.masks import MaskDocument, RefineSettings
from cleanframe.masks.refine import blend_alpha
from cleanframe.media import FrameReader, YuvCodec, probe
from cleanframe.media.color import to_display_rgb, to_planar
from cleanframe.project import ProcessSettings, Project
from cleanframe.desk.engine import Engine
from cleanframe.desk.results import Found, Results

log = logging.getLogger(__name__)
METHODS = [("propainter", "High quality"), ("sttn", "Steady"), ("lama", "Balanced"), ("opencv", "Fast")]


@dataclass
class Plane:
    data: memoryview
    width: int
    height: int
    stride: int


def _planes(frame) -> list[Plane]:
    return [Plane(memoryview(p), p.width, p.height, p.line_size) for p in frame.planes[:3]]


@dataclass
class Shown:
    index: int
    planes: list[Plane]
    cleaned: list[Plane]
    codec: YuvCodec
    keep: tuple = ()  # The frames that own the memory.
    done: list = field(default_factory=list)
    repaired: bool = False


class Player(QThread):
    """Decodes on its own thread. Blending in results is done by the same code as for exporting."""

    AHEAD = 4
    shown = Signal(object)
    failed = Signal(str)
    stopped = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._wake = threading.Condition()
        self._request: tuple | None = None
        self._quit = False
        self.compositor = None
        self.dropped = 0
        self.start()

    def ask(self, *request) -> None:
        with self._wake:
            if self._request and self._request[0] == "open" and request[0] == "seek":
                request = (*self._request[:3], request[1])
            self._request = request
            self._wake.notify_all()

    def close(self) -> None:
        with self._wake:
            self._quit = True
            self._wake.notify_all()
        self.wait(5000)

    def run(self) -> None:
        reader = None
        while True:
            with self._wake:
                self._wake.wait_for(lambda: self._request or self._quit)
                if self._quit:
                    break
                r, self._request = self._request, None
            try:
                if r[0] == "open":
                    if reader:
                        reader.close()
                    reader = FrameReader(r[1], r[2])
                    self.shown.emit(self._prepare(r[3] if len(r) > 3 else 0, reader.frame(r[3] if len(r) > 3 else 0)))
                elif reader and r[0] == "seek":
                    self.shown.emit(self._prepare(r[1], reader.frame(r[1])))
                elif reader:
                    self._play(reader, *r[1:])
            except CleanFrameError as exc:
                self.failed.emit(exc.full_text())
        if reader:
            reader.close()

    def _prepare(self, i: int, frame) -> Shown:
        blend = self.compositor
        planar = to_planar(frame)
        first = _planes(planar)
        codec = YuvCodec.for_frame(planar)
        if blend is None or not blend.state(i)[0]:
            return Shown(i, first, first, codec, (planar,))
        # Blending changes the frame it is given, so the original has to be copied first.
        first = [Plane(memoryview(bytes(p.data)), p.width, p.height, p.stride) for p in first]
        result = blend.apply(planar, i)
        if not result.changed:
            return Shown(i, first, first, codec, (), result.done)
        return Shown(i, first, _planes(result.frame), codec, (result.frame,), result.done, True)

    def _play(self, reader, start: int, stop: int, speed: float, loop: bool) -> None:
        index, ahead = reader.index, deque()

        def show_next() -> bool:
            due, ready = ahead.popleft()
            shown = ready.result()
            with self._wake:
                # Windows ends such a wait up to 16 ms late, so the last stretch is slept, which is exact.
                if self._wake.wait_for(lambda: self._request or self._quit, max(0, due - time.perf_counter() - 0.017)):
                    return False
            time.sleep(max(0, due - time.perf_counter()))
            self.shown.emit(shown)
            return True

        with ThreadPoolExecutor(2) as pool:
            while True:
                origin = time.perf_counter() + 0.1 - index.time(start) / speed
                for i, frame in reader.frames(start, stop):
                    due = origin + index.time(i) / speed
                    late = time.perf_counter() - due
                    with self._wake:
                        if self._request or self._quit:
                            return
                    if late > 0:
                        self.dropped += 1
                        if late > 1:
                            origin += late
                        continue
                    ahead.append((due, pool.submit(self._prepare, i, frame)))
                    if len(ahead) >= self.AHEAD and not show_next():
                        return
                while ahead:
                    if not show_next():
                        return
                if not loop:
                    break
        self.stopped.emit()


class Thumbs(QQuickImageProvider):
    """``image://thumbs/<version>/<frame>``. Qt asks on a thread of its own and drops what scrolled away."""

    LIMIT = 600

    def __init__(self) -> None:
        super().__init__(QQuickImageProvider.ImageType.Image, QQuickImageProvider.Flag.ForceAsynchronousImageLoading)
        self.media = None
        self._reader, self._for = None, None
        self._cache: OrderedDict = OrderedDict()
        self.made = 0

    def requestImage(self, name, size, _wanted):
        blank = QImage(16, 9, QImage.Format.Format_RGB32)
        blank.fill(0x101216)
        if self.media is None:
            return blank
        key = (id(self.media), int(name.split("/")[-1]))
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]
        if self._for is not self.media:
            if self._reader:
                self._reader.close()
            self._reader, self._for = FrameReader(*self.media), self.media
            self._cache.clear()
        try:
            rgb = to_display_rgb(self._reader.frame(key[1]))
        except (CleanFrameError, OSError):
            return blank
        w = round(108 * rgb.shape[1] / rgb.shape[0])
        rgb = np.ascontiguousarray(cv2.resize(rgb, (w, 108), interpolation=cv2.INTER_AREA))
        image = QImage(rgb.data, w, 108, w * 3, QImage.Format.Format_RGB888).copy()
        self._cache[key] = image
        self.made += 1
        while len(self._cache) > self.LIMIT:
            self._cache.popitem(last=False)
        return image


class Marks:
    """Paint, expansion and feather as one picture, from the same functions that the export uses."""

    def __init__(self) -> None:
        self.data: np.ndarray | None = None
        self.stamp = 0
        self.last_ms = 0.0
        self.counts = [0, 0, 0]

    def update(self, doc: MaskDocument, area: tuple | None = None) -> None:
        begun = time.perf_counter()
        w, h = doc.width, doc.height
        if self.data is None or self.data.shape[:2] != (h, w):
            self.data, area = np.zeros((h, w, 4), np.uint8), None
        s = doc.settings_of(doc.layer)
        reach = abs(s.expand) + max(0, s.feather) + 3
        x, y, rw, rh = area or (0, 0, w, h)
        a, b, c, d = max(0, x - reach), max(0, y - reach), min(w, x + rw + reach), min(h, y + rh + reach)
        a2, b2, c2, d2 = max(0, a - reach), max(0, b - reach), min(w, c + reach), min(h, d + reach)
        out = np.zeros((d2 - b2, c2 - a2, 4), np.uint8)
        if doc.layer.visible and doc.layer.enabled:
            paint = doc.layer.bitmap[b2:d2, a2:c2]
            if paint.any():
                box = cv2.boundingRect(paint)
                bx, by = max(0, box[0] - reach), max(0, box[1] - reach)
                part = np.s_[by : box[1] + box[3] + reach, bx : box[0] + box[2] + reach]
                alpha = blend_alpha(paint[part] > 0, RefineSettings(s.expand, s.feather))
                out[part][..., 0] = paint[part]
                out[part][..., 1] = np.where(alpha >= 1, 255, 0)
                out[part][..., 2] = np.rint(alpha * 255)
        for n, layer in enumerate(doc.layers):
            if n != doc.current and layer.visible and layer.enabled:
                out[..., 3] |= layer.bitmap[b2:d2, a2:c2]
        self.data[b:d, a:c] = out[b - b2 : d - b2, a - a2 : c - a2]
        self.stamp += 1
        self.last_ms = 1000 * (time.perf_counter() - begun)

    def count(self) -> None:
        d = self.data
        paint, core, alpha = d[..., 0] > 0, d[..., 1] > 0, d[..., 2] > 0
        self.counts = [int(paint.sum()), int((core & ~paint).sum()), int((alpha & ~core).sum())]


class Areas(QAbstractListModel):
    ROLES = ("name", "start", "stop", "on", "seen", "locked", "percent", "runs", "painted", "chosen", "own")

    def __init__(self, studio) -> None:
        super().__init__()
        self.studio, self.rows = studio, []

    def rowCount(self, _parent=QModelIndex()) -> int:  # noqa: B008
        return len(self.rows)

    def roleNames(self) -> dict:
        return {Qt.ItemDataRole.UserRole + n: r.encode() for n, r in enumerate(self.ROLES)}

    def data(self, index, role):
        return self.rows[index.row()][self.ROLES[role - Qt.ItemDataRole.UserRole]]

    def refresh(self) -> None:
        s, rows = self.studio, []
        for n, x in enumerate(s.document.layers if s.document else []):
            state = s.found.areas.get(x.id)
            ready = state.ready[x.start : x.stop] if state is not None and len(state.ready) >= x.stop else np.zeros(0, bool)
            edges = np.flatnonzero(np.diff(np.r_[0, ready.astype(np.int8), 0]))
            rows.append({"name": x.name, "start": x.start, "stop": x.stop, "on": x.enabled, "seen": x.visible, "locked": x.locked,
                         "percent": int(100 * ready.mean()) if len(ready) else 0, "painted": not x.is_empty(), "chosen": n == s.document.current,
                         "runs": [[int(a) + x.start, int(b) + x.start] for a, b in edges.reshape(-1, 2)], "own": x.settings is not None})
        if len(rows) == len(self.rows):
            for n, (old, new) in enumerate(zip(self.rows, rows, strict=True)):
                if old != new:
                    self.rows[n] = new
                    self.dataChanged.emit(self.index(n), self.index(n))
        else:  # The delegates are only made anew when there are more or fewer of them.
            self.beginResetModel()
            self.rows = rows
            self.endResetModel()


class Studio(QObject):
    pictureChanged = Signal()
    positionChanged = Signal()
    mediaChanged = Signal()
    documentChanged = Signal()
    resultsChanged = Signal()
    jobChanged = Signal()
    playingChanged = Signal()
    said = Signal(str, bool)
    pictureWanted = Signal(str)  # For tests: save the window as a picture.

    def __init__(self, ai: bool = True) -> None:
        super().__init__()
        self.info = self.index = self.document = None
        self.shown: Shown | None = None
        self.marks = Marks()
        self.found = Found()
        self.position, self._playing = 0, False
        self.previews: list = []
        self.project_id = ""
        self.path = ""
        self.unsaved = False
        self.job: dict = {}
        self.hardware: dict = {}
        self.trouble = "" if ai else "Started without the AI engine."
        self._temp = tempfile.TemporaryDirectory(prefix="cleanframe-quick-", ignore_cleanup_errors=True)
        self.thumbs = Thumbs()
        self.player = Player()
        self.player.shown.connect(self._shown)
        self.player.failed.connect(lambda t: self.said.emit(t, True))
        self.player.stopped.connect(self._stopped)
        self.results = Results()
        self.results.found.connect(self._found)
        self.areas = Areas(self)
        self._later = QTimer(self, singleShot=True, interval=150, timeout=self._ask)
        self.engine = None
        if ai:
            self.engine = Engine()
            self.engine.ready.connect(self._ready)
            self.engine.broken.connect(self._broken)

    # -- media
    @Slot(QUrl)
    def openUrl(self, url: QUrl) -> None:
        self.open(url.toLocalFile())

    @Slot(str)
    def open(self, path: str) -> None:
        try:
            project = None
            source = path
            if path.lower().endswith(".cleanframe"):
                project = Project.load(Path(path))
                old = Path(project.source["path"])
                source = str(next((p for p in (old, Path(path).with_name(old.name)) if p.is_file()), old))
            info, index = probe(source)
            if project and project.source.get("fingerprint") not in (None, info.fingerprint):
                raise CleanFrameError("This is not the video that the project was made with.", str(source))
        except CleanFrameError as exc:
            self.said.emit(exc.full_text(), True)
            return
        self.info, self.index, self.path = info, index, path
        if project:
            self.document, self.project_id, self.previews = project.document, project.id, [tuple(r) for r in project.previews]
            self.document.defaults = project.defaults()
        else:
            self.document = MaskDocument(info.width, info.height, len(index))
            r = RefineSettings.for_height(info.height)
            self.document.defaults = replace(self.document.defaults, expand=r.expand, feather=r.feather)
            self.project_id, self.previews = Project(info.identity(), (info.width, info.height), self.document).id, []
        self.position, self._playing, self.found, self.shown, self.unsaved = 0, False, Found(), None, False
        self.player.compositor = None
        self.thumbs.media = (info, index)
        self.marks.data = None
        self.marks.update(self.document)
        self.marks.count()
        self.player.ask("open", info, index)
        self.mediaChanged.emit()
        self.positionChanged.emit()
        self._changed(False)

    def project(self) -> Project:
        d = self.document.defaults
        return Project(self.info.identity(), (self.info.width, self.info.height), self.document,
                       refine=RefineSettings(d.expand, d.feather),
                       process=ProcessSettings(backend=d.backend, context=d.context, window=d.window),
                       id=self.project_id, previews=list(self.previews))

    @Slot(QUrl)
    def saveUrl(self, url: QUrl) -> None:
        self.save(url.toLocalFile())

    @Slot(str)
    def save(self, path: str) -> None:
        try:
            self.project().save(Path(path))
        except OSError as exc:
            self.said.emit(f"The project could not be saved.\n{exc}", True)
            return
        self.path, self.unsaved = path, False
        self.mediaChanged.emit()
        self.said.emit("Project saved", False)

    def _shown(self, s: Shown) -> None:
        self.shown = s
        if self._playing and self.position != s.index:
            self.position = s.index
            self.positionChanged.emit()
        self.pictureChanged.emit()

    def _stopped(self) -> None:
        self._playing = False
        self.playingChanged.emit()
        self.player.ask("seek", self.position)

    @Slot(int)
    def seek(self, i: int) -> None:
        if self.index is None:
            return
        i = min(max(0, i), len(self.index) - 1)
        if self._playing:
            self._playing = False
            self.playingChanged.emit()
        elif i == self.position and self.shown:
            return
        self.position = i
        self.positionChanged.emit()
        self.player.ask("seek", i)

    @Slot(float)
    def skip(self, seconds: float) -> None:
        if self.index is not None:
            self.seek(self.index.at_time(min(max(0.0, self.index.time(self.position) + seconds), self.index.duration)))

    @Slot(float, bool)
    def togglePlay(self, speed: float, loop: bool) -> None:
        if self.index is None:
            return
        if self._playing:
            return self.seek(self.position)
        here = next((r for r in reversed(self.previews) if r[0] <= self.position < r[1]), None)
        start, stop = here or (self.position if self.position + 1 < len(self.index) else 0, len(self.index))
        self._playing = True
        self.playingChanged.emit()
        self.player.ask("play", start, stop, speed, loop)

    # -- areas and paint
    def _changed(self, unsaved: bool = True) -> None:
        self.unsaved = self.unsaved or unsaved
        self.areas.refresh()
        self.documentChanged.emit()
        self._later.start()

    def _restain(self, area=None, count: bool = True) -> None:
        self.marks.update(self.document, area)
        if count:
            self.marks.count()
        self.pictureChanged.emit()

    def _ask(self) -> None:
        if self.info:
            self.results.ask(self.project())

    @Slot(result=bool)
    def beginStroke(self) -> bool:
        if self.document is None:
            return False
        if self.document.layer.locked:
            self.said.emit("This area is locked.", False)
            return False
        self.document.checkpoint()
        return True

    @Slot("QVariantList", float, bool)
    def stroke(self, points: list, size: float, erase: bool) -> None:
        self._restain(self.document.stroke([tuple(p) for p in points], size, erase), False)

    @Slot(float, float, float, float, bool)
    def rectangle(self, x0: float, y0: float, x1: float, y1: float, erase: bool) -> None:
        self._restain(self.document.rectangle(x0, y0, x1, y1, erase), False)
        self.endStroke()

    @Slot()
    def endStroke(self) -> None:
        self.marks.count()
        self._changed()

    @Slot(bool)
    def undo(self, redo: bool) -> None:
        if self.document and (self.document.redo() if redo else self.document.undo()):
            self._restain()
            self._changed()

    @Slot(str)
    def areaAction(self, what: str) -> None:
        d = self.document
        if d is None:
            return
        if what in ("clear", "delete", "start", "stop") and d.layer.locked:
            return self.said.emit("This area is locked.", False)
        match what:
            case "add":
                d.add_layer()
            case "duplicate":
                d.duplicate_layer()
            case "delete":
                d.remove_layer(d.current)
            case "clear":
                d.clear()
            case "start":
                d.checkpoint()
                d.set_range(self.position, max(d.layer.stop, self.position + 1))
            case "stop":
                d.checkpoint()
                d.set_range(min(d.layer.start, self.position), self.position + 1)
        self._restain()
        self._changed()

    @Slot(int)
    def choose(self, n: int) -> None:
        if n != self.document.current:
            self.document.current = n
            self._restain()
            self._changed(False)

    @Slot(int, str)
    def flip(self, n: int, what: str) -> None:
        x = self.document.layers[n]
        setattr(x, what, not getattr(x, what))
        self._restain()
        self._changed()

    @Slot(int, str)
    def rename(self, n: int, name: str) -> None:
        if name.strip():
            self.document.layers[n].name = name.strip()
            self._changed()

    @Slot(int, int, int, bool)
    def setRange(self, n: int, start: int, stop: int, first: bool) -> None:
        x = self.document.layers[n]
        if x.locked:
            return
        if first:
            self.document.checkpoint()
        start = min(max(0, start), len(self.index) - 1)
        x.start, x.stop = start, min(max(start + 1, stop), len(self.index))
        self._changed()

    @Slot(str, "QVariant")
    def setValue(self, name: str, value) -> None:
        d = self.document
        if d is None or d.layer.locked:
            return
        now = d.settings_of(d.layer)
        value = type(getattr(now, name))(value)
        if value != getattr(now, name):
            new = replace(now, **{name: value})
            if d.layer.settings is not None:
                d.layer.settings = new
            else:
                d.defaults = new
            self._restain()
            self._changed()

    @Slot(bool)
    def setOwn(self, on: bool) -> None:
        self.document.layer.settings = self.document.defaults if on else None
        self._restain()
        self._changed()

    # -- results and jobs
    def _found(self, found: Found) -> None:
        if found.error:
            return self.said.emit(found.error, True)
        if found.number < self.results.asked:
            return
        self.found = found
        self.player.compositor = found.compositor
        self.areas.refresh()
        self.resultsChanged.emit()
        if not self._playing and self.index is not None:
            self.player.ask("seek", self.position)

    def _ready(self, hardware: dict) -> None:
        self.hardware = hardware
        self.jobChanged.emit()

    def _broken(self, why: str) -> None:
        self.trouble = why
        self.jobChanged.emit()

    def _start(self, op: str, title: str, **data) -> None:
        if self.job:
            return self.said.emit("Something is being cleaned already.", False)
        if not self.engine or not self.hardware:
            return self.said.emit(self.trouble or "The AI engine is still starting.", False)
        if not self.document.used_layers():
            return self.said.emit("Paint something first.", False)
        path = Path(self._temp.name) / "job.cleanframe"
        self.project()._write(path)
        self.job = {"title": title, "stage": "Preparing", "fraction": 0.0, "since": time.monotonic(), "paused": False}
        self.jobChanged.emit()

        def progress(stage: str, fraction: float) -> None:
            self.job.update(stage=stage, fraction=fraction)
            self.jobChanged.emit()

        def over(text: str, bad: bool = False) -> None:
            self.job = {}
            self.jobChanged.emit()
            self.said.emit(text, bad)
            self._ask()

        self.engine.request(op, project=str(path), progress=progress,
                            done=lambda r: over(f"{title}: finished in {r['seconds']:.0f} s"),
                            failed=lambda m, h: over(f"{title} failed. {m}\n{h}", True),
                            cancelled=lambda: over(f"{title}: stopped. Finished parts are kept."),
                            event=lambda _m: self._later.start(), **data)

    @Slot(float)
    def preview(self, seconds: float) -> None:
        layers = self.document.used_layers() if self.document else []
        if not layers:
            return self.said.emit("Paint something first.", False)
        t, half = self.index, seconds / 2
        low, high = min(x.start for x in layers), max(x.stop for x in layers)
        middle = max(t.time(low) + half, min(t.time(self.position), t.time(min(high, len(t) - 1)) - half))
        r = max(low, t.at_time(max(0.0, middle - half))), min(high, t.at_time(middle + half) + 1)
        here = next((p for p in reversed(self.previews) if p[0] <= self.position < p[1] and abs((p[1] - p[0]) - (r[1] - r[0])) <= 2), r)
        if here not in self.previews:
            self.previews.append(here)
        self._start("reconstruct", "Preview", ranges=[here], areas=None, force=False, quick=False)

    @Slot()
    def cleanAll(self) -> None:
        self._start("reconstruct", "Clean everything", ranges=[(0, len(self.index))], areas=None, force=False, quick=False)

    @Slot(QUrl)
    def exportUrl(self, url: QUrl) -> None:
        self.export(url.toLocalFile())

    @Slot(str)
    def export(self, target: str) -> None:
        if Path(target).resolve() == Path(self.info.path).resolve():
            return self.said.emit("The original video is never overwritten. Choose another name.", True)
        self._start("export", "Export", target=target, clean=True)

    @Slot(str)
    def control(self, what: str) -> None:
        if self.job:
            if what == "pause":
                what = "resume" if self.job["paused"] else "pause"
                self.job["paused"] = what == "pause"
                self.jobChanged.emit()
            self.engine.control(what)

    # -- what the window reads
    def _name(self) -> str:
        return Path(self.path).name if self.path else ""

    def _about(self) -> str:
        if not self.info:
            return ""
        w, h = self.info.display_size
        return f"{w} × {h}   " + ("variable fps" if self.index.is_variable else f"{self.info.frame_rate:g} fps")

    @Slot(int, result=float)
    def timeOf(self, i: int) -> float:
        return self.index.time(min(max(0, i), len(self.index) - 1)) if self.index is not None and i < len(self.index) else self._duration()

    @Slot(float, result=int)
    def frameAt(self, t: float) -> int:
        return self.index.at_time(min(max(0.0, t), self.index.duration)) if self.index is not None else 0

    @Slot(float, result=str)
    def clock(self, t: float) -> str:
        t = max(0.0, t)
        return f"{int(t // 60)}:{t % 60:06.3f}"

    def _duration(self) -> float:
        return float(self.index.duration) if self.index is not None else 0.0

    def _state(self) -> int:
        f = self.found.overall
        return int(f[self.position]) if f is not None and self.position < len(f) else 0

    def _settings(self) -> dict:
        if not self.document:
            return {"backend": "propainter", "expand": 0, "feather": 0, "context": 1.0, "window": 0, "own": False}
        s = self.document.settings_of(self.document.layer)
        return {"backend": s.backend, "expand": s.expand, "feather": s.feather, "context": s.context, "window": s.window,
                "own": self.document.layer.settings is not None}

    def _engine_text(self) -> str:
        if self.trouble:
            return "AI engine: " + self.trouble
        if not self.hardware:
            return "AI engine is starting" if self.engine else ""
        return self.hardware.get("gpu") or "Processor"

    def _job(self) -> dict:
        j = self.job
        if not j:
            return {"on": False, "title": "", "stage": "", "fraction": 0.0, "paused": False, "seconds": 0.0}
        return {"on": True, "title": j["title"], "stage": j["stage"], "fraction": j["fraction"], "paused": j["paused"],
                "seconds": time.monotonic() - j["since"]}

    name = Property(str, _name, notify=mediaChanged)
    about = Property(str, _about, notify=mediaChanged)
    isOpen = Property(bool, lambda s: s.info is not None, notify=mediaChanged)
    videoWidth = Property(int, lambda s: s.info.width if s.info else 16, notify=mediaChanged)
    videoHeight = Property(int, lambda s: s.info.height if s.info else 9, notify=mediaChanged)
    frames = Property(int, lambda s: len(s.index) if s.index is not None else 0, notify=mediaChanged)
    duration = Property(float, _duration, notify=mediaChanged)
    media = Property(int, lambda s: id(s.info) % 2**31, notify=mediaChanged)
    frame = Property(int, lambda s: s.position, notify=positionChanged)
    time_ = Property(float, lambda s: float(s.index.time(s.position)) if s.index is not None else 0.0, notify=positionChanged)
    playing = Property(bool, lambda s: s._playing, notify=playingChanged)
    areaModel = Property(QObject, lambda s: s.areas, constant=True)
    settings = Property("QVariantMap", _settings, notify=documentChanged)
    counts = Property("QVariantList", lambda s: s.marks.counts, notify=documentChanged)
    canUndo = Property(bool, lambda s: bool(s.document and s.document.can_undo()), notify=documentChanged)
    canRedo = Property(bool, lambda s: bool(s.document and s.document.can_redo()), notify=documentChanged)
    dirty = Property(bool, lambda s: s.unsaved, notify=documentChanged)
    coverage = Property("QVariantList", lambda s: [list(c) for c in s.found.coverage], notify=resultsChanged)
    state = Property(int, _state, notify=resultsChanged)
    engineText = Property(str, _engine_text, notify=jobChanged)
    engineReady = Property(bool, lambda s: bool(s.hardware), notify=jobChanged)
    work = Property("QVariantMap", _job, notify=jobChanged)
    methods = Property("QVariantList", lambda _s: [{"id": a, "name": b} for a, b in METHODS], constant=True)

    def close(self) -> None:
        self.player.close()
        self.results.close()
        if self.engine:
            self.engine.close()
        self._temp.cleanup()
