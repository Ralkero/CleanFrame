"""The sheet that uses the open project's areas for several videos: ``studio.batch``. See desk/batch.py."""

from __future__ import annotations

import logging
import shutil
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PySide6.QtCore import Property, QObject, QRectF, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QImage, QPainter
from PySide6.QtQuick import QQuickPaintedItem

from ..desk import batch, previews, targets
from ..desk.batch import NO, WARN, Entry, Pattern
from ..desk.opening import VIDEOS
from ..desk.queue import OVER, Task
from ..errors import CleanFrameError
from ..masks import refined
from ..media import FrameReader, probe
from ..media.color import shrunk_rgb
from ..media.writer import ENCODERS, QUALITY_LABELS
from ..pipeline.composite import Compositor
from ..pipeline.resolve import Resolution
from ..pipeline.shape import ShapeCache
from ..pipeline.store import Library
from ..project import ExportSettings, Project
from .canvas import color
from .work import size_text

log = logging.getLogger(__name__)
WIDEST = 1280  # Of the sample picture.
SUFFIXES = {"": "Like each video", ".mp4": "MP4", ".mkv": "MKV", ".mov": "MOV", ".webm": "WebM"}
ADD_FILTER = f"Videos ({' '.join(f'*.{s}' for s in VIDEOS)});;All files (*)"


class Batch(QObject):
    changed = Signal()
    pictured = Signal()
    _probed = Signal(str, object, object)  # Entry, info and index, or an error text and None.
    _sampled = Signal(int, object, object, str)  # Request, picture, mask, what it shows.

    def __init__(self, studio) -> None:
        super().__init__()
        self.s = studio
        self.pattern: Pattern | None = None
        self.entries: list[Entry] = []
        self.current = -1
        self.at = 0.4  # Where in the video the sample is, from 0 to 1.
        self.picture: QImage | None = None
        self.mask: QImage | None = None
        self.shows = ""  # "cleaned", "original", or an error.
        self._mask_shift = (0, 0)  # What the mask picture contains already.
        self._cleaned = False
        self._number = 0  # Of the last sample that was asked for.
        self._readers = self._samplers = None
        self._open: tuple[str, FrameReader] | None = None  # Belongs to the sampling thread.
        self._shapes = ShapeCache()
        self.folder, self.names, self.suffix, self.encoder = "", "", "", ""
        self.quality, self.times, self.subtitles = "high", batch.SAME_TIME, True
        self._probed.connect(self._read)
        self._sampled.connect(self._show)

    # -- opening and closing
    def show(self) -> None:
        s = self.s
        if not s.edit.document or not s.edit.document.used_layers():
            return s.say("Paint what should disappear first. Then the same areas can be used for more videos.",
                         action="tool.brush", button="Take the brush")
        if not s.work.ready_for(s.edit.document.used_layers()):
            return None
        if s.encoders is None and s.engine:
            s.say("Checking which formats this computer can write…")
            return s.look_for_encoders(self.show)
        s.play.halt()
        if self.pattern is None or self.pattern.info.fingerprint != s.info.fingerprint:
            self.entries, self.current = [], -1
        self.pattern = Pattern(s.project(), s.info, s.index)
        last = s.prefs.get("export_last")
        self.folder = s.store.value("export_folder", "") or str(Path(s.info.path).parent)
        self.names = s.prefs.get("export_name")
        self.suffix, self.encoder = last.get("suffix") or "", last.get("encoder") or ""
        self.quality, self.subtitles = last.get("quality") or "high", last.get("subtitles", True)
        self._fit_codec()
        self._recheck()
        self.changed.emit()
        s.batchWanted.emit()
        self._sample()
        return None

    @Slot()
    def leave(self) -> None:
        """The sheet closed. The list stays for as long as this video is open."""
        self._number += 1
        if self._samplers:
            self._samplers.submit(self._shut)

    def forget(self) -> None:
        """Another video was opened in the window."""
        self.leave()
        self.pattern, self.entries, self.current, self.picture, self.mask = None, [], -1, None, None
        self.changed.emit()

    def close(self) -> None:
        self._number += 1
        for pool in (self._readers, self._samplers):
            if pool:
                pool.shutdown(wait=True, cancel_futures=True)
        self._shut()

    def _shut(self) -> None:
        if self._open:
            self._open[1].close()
        self._open = None

    # -- the list
    @Slot()
    def pick(self) -> None:
        start = str(Path(self.entries[-1].path if self.entries else self.s.info.path).parent)
        self.add(self.s.dialogs.pick_many("Add videos", start, ADD_FILTER))

    @Slot("QVariantList")
    def drop(self, urls: list) -> None:
        self.add([QUrl(u).toLocalFile() if str(u).startswith("file:") else str(u) for u in urls])

    def add(self, files: list[str]) -> None:
        have, new = {targets.key(e.path) for e in self.entries}, []
        for f in files:
            for path in sorted(p for p in Path(f).iterdir() if p.is_file()) if Path(f).is_dir() else [Path(f)]:
                if path.suffix.lower().lstrip(".") in VIDEOS and targets.key(path) not in have:
                    have.add(targets.key(path))
                    new.append(Entry(path))
        if not new:
            return
        self.entries += new
        self._readers = self._readers or ThreadPoolExecutor(1, "batch-read")
        for e in new:
            self._readers.submit(self._probe, e.id, e.path)
        if self.current < 0:
            self.select(len(self.entries) - len(new))
        self.changed.emit()

    def _probe(self, key: str, path: Path) -> None:
        try:
            self._probed.emit(key, *probe(path))
        except CleanFrameError as exc:
            self._probed.emit(key, exc.full_text().split("\n")[0], None)
        except Exception as exc:
            log.exception("A video of a batch could not be read")
            self._probed.emit(key, f"It cannot be read ({type(exc).__name__}).", None)

    def _read(self, key: str, info, index) -> None:
        e = next((e for e in self.entries if e.id == key), None)
        if e is None:
            return
        if index is None:
            e.error, e.on = info, False
        else:
            e.info, e.index = info, index
            self._recheck()
            e.on = e.usable
        if self._entry() is e:
            self._sample()
        self.changed.emit()

    def _recheck(self) -> None:
        for n, e in enumerate(self.entries):
            if e.info:
                e.notes = batch.check(self.pattern, e, self.times, self.entries[:n])
                e.on = e.on and e.usable

    def _entry(self) -> Entry | None:
        return self.entries[self.current] if 0 <= self.current < len(self.entries) else None

    @Slot(int)
    def select(self, n: int) -> None:
        if 0 <= n < len(self.entries) and n != self.current:
            self.current = n
            self.picture = self.mask = None
            self._sample()
            self.changed.emit()

    @Slot(int, bool)
    def tick(self, n: int, on: bool) -> None:
        self.entries[n].on = on and self.entries[n].usable
        self.changed.emit()

    @Slot(int)
    def drop_out(self, n: int) -> None:
        del self.entries[n]
        self.current = min(self.current - (n < self.current), len(self.entries) - 1)
        self.picture = self.mask = None
        self._recheck()
        self._sample()
        self.changed.emit()

    # -- the sample picture
    @Slot(float)
    def seek(self, at: float) -> None:
        self.at = min(1.0, max(0.0, at))
        self._sample()
        self.changed.emit()

    @Slot(bool)
    def set_cleaned(self, on: bool) -> None:
        self._cleaned = on
        self._sample()
        self.changed.emit()

    def frame(self) -> int:
        e = self._entry()
        return round(self.at * (len(e.index) - 1)) if e and e.index else 0

    def _project(self, e: Entry) -> Project:
        return batch.project(self.pattern, e, self.times, self.settings())

    def _sample(self) -> None:
        self._number += 1
        e = self._entry()
        if e is None or e.info is None:
            self.picture = self.mask = None
            return self.pictured.emit()
        fits = not any(level == NO for level, _ in e.notes)
        self._samplers = self._samplers or ThreadPoolExecutor(1, "batch-sample")
        self._samplers.submit(self._make, self._number, e, self.frame(), self._project(e) if fits else None,
                              self._cleaned)
        return None

    def _make(self, number: int, e: Entry, frame: int, project: Project | None, cleaned: bool) -> None:
        """On the sampling thread."""
        if number != self._number:
            return
        try:
            if self._open is None or self._open[0] != e.id:
                self._shut()
                self._open = e.id, FrameReader(e.info, e.index, 4)
            picture, shows = self._open[1].frame(frame), "original"
            if project and cleaned:
                match = Resolution(project.document, project.defaults(), len(e.index), e.info.fingerprint, Library(),
                                   self._shapes, project_id=project.id,
                           strict=project.process.strict_input)
                compositor = Compositor(match.pieces, on_damage=lambda _p: None)
                if compositor.state(frame)[0]:
                    picture, shows = compositor.apply(picture, frame).frame, "cleaned"
            w, h = e.info.display_size
            by = min(1.0, WIDEST / max(w, h))
            size = max(2, round(w * by)), max(2, round(h * by))
            turn = e.info.rotation // 90
            stored = size[::-1] if turn % 2 else size
            rgb = np.ascontiguousarray(np.rot90(shrunk_rgb(picture, *stored), turn))
            image = QImage(rgb.data, size[0], size[1], rgb.strides[0], QImage.Format.Format_RGB888).copy()
            mask = self._drawn(project, frame, stored, turn) if project and shows != "cleaned" else None
            self._sampled.emit(number, image, mask, shows)
        except (CleanFrameError, OSError, ValueError) as exc:
            log.warning("No sample picture", exc_info=True)
            self._sampled.emit(number, None, None, str(exc))

    @staticmethod
    def _drawn(project: Project, frame: int, size: tuple[int, int], turn: int) -> QImage:
        """What will be replaced, as a transparent picture with a clear outline."""
        import cv2

        hole = np.zeros(size[::-1], np.uint8)
        for layer in project.document.used_layers():
            if layer.start <= frame < layer.stop:
                part = refined(layer.bitmap > 127, project.settings_of(layer).refine, layer.protected()).hole
                hole |= (cv2.resize(part.astype(np.float32), size, interpolation=cv2.INTER_AREA) > 0.2).astype(np.uint8)
        edge = cv2.dilate(hole, np.ones((3, 3), np.uint8)) - hole
        out = np.zeros((*hole.shape, 4), np.uint8)
        tint = color("paint")
        out[hole > 0] = (tint.blue() * 80 // 255, tint.green() * 80 // 255, tint.red() * 80 // 255, 80)
        out[edge > 0] = (255, 255, 255, 255)
        out = np.ascontiguousarray(np.rot90(out, turn))
        return QImage(out.data, out.shape[1], out.shape[0], out.strides[0],
                      QImage.Format.Format_ARGB32_Premultiplied).copy()

    def _show(self, number: int, picture, mask, shows: str) -> None:
        if number != self._number:
            return
        e = self._entry()
        self.picture, self.mask, self.shows, self._mask_shift = picture, mask, shows, e.shift
        if picture is not None and not e.seen:
            e.seen = True
            self.changed.emit()
        self.pictured.emit()

    def offset(self) -> tuple[float, float]:
        """How far the mask was moved since it was drawn, as a share of the picture shown."""
        e = self._entry()
        if e is None or e.info is None:
            return 0.0, 0.0
        x = (e.shift[0] - self._mask_shift[0]) / e.info.width
        y = (e.shift[1] - self._mask_shift[1]) / e.info.height
        return ((x, y), (y, -x), (-x, -y), (-y, x))[e.info.rotation // 90]

    @Slot(float, float)
    def drag(self, x: float, y: float) -> None:
        """Move this video's areas, by a share of the picture shown. ``settle`` ends it."""
        e = self._entry()
        if e and e.info:
            x, y = ((x, y), (-y, x), (-x, -y), (y, -x))[e.info.rotation // 90]
            self._shift(e, e.shift[0] + round(x * e.info.width), e.shift[1] + round(y * e.info.height))
            self.pictured.emit()

    @Slot(int, int)
    def nudge(self, x: int, y: int) -> None:
        """By pixels of the video. Two zeros put the areas back."""
        e = self._entry()
        if e and e.info:
            if x or y:
                x, y = ((x, y), (-y, x), (-x, -y), (y, -x))[e.info.rotation // 90]
                self._shift(e, e.shift[0] + x, e.shift[1] + y)
            else:
                self._shift(e, 0, 0)
            self.settle()

    @staticmethod
    def _shift(e: Entry, x: int, y: int) -> None:
        e.shift = max(-e.info.width, min(e.info.width, x)), max(-e.info.height, min(e.info.height, y))

    @Slot()
    def settle(self) -> None:
        self._recheck()
        self._sample()
        self.changed.emit()

    @Slot()
    def preview(self) -> None:
        """A short piece around the sample, to judge this video before the whole of it is made."""
        e = self._entry()
        if e is None or not e.usable:
            return
        project = self._project(e)
        layers, frame = project.document.used_layers(), self.frame()
        ranges = previews.limited([previews.clip(e.index, frame, min(2.0, self.s.prefs.get("clip")), layers, [])],
                                  layers)
        if not ranges:
            return self.s.say("No area is active at this moment. Choose another one.")
        q = self.s.work.queue
        self._cleaned = True
        task = q.add(Task("preview", f"Sample of “{e.path.name}”", e.project_id, e.path.name, ranges=ranges), project)
        while q.waiting() and q.waiting()[0] is not task and task in q.waiting():
            q.move(task.id, -1)
        self.changed.emit()

    def queue_changed(self, task: Task | None = None) -> None:
        """Something in the queue ended."""
        if task is not None and self.pattern and any(e.project_id == task.project_id for e in self.entries):
            e = self._entry()
            if e and e.project_id == task.project_id:
                self._sample()
        self.changed.emit()

    # -- what comes out
    def settings(self) -> ExportSettings:
        return ExportSettings(self.encoder, self.quality, self.subtitles)

    def _codecs(self) -> list:
        return [e for e in ENCODERS if e.id in (self.s.encoders or []) and
                (not self.suffix or self.suffix in e.containers)]

    def _fit_codec(self) -> None:
        if self.encoder not in {e.id for e in self._codecs()}:
            self.encoder = ""

    @Slot(str, "QVariant")
    def choose(self, what: str, value) -> None:
        if what == "names":
            if targets.wrong(value):
                return self.changed.emit()
        elif what == "folder":
            value = value or self.s.dialogs.pick_folder("Where to save the cleaned videos", self.folder)
            if not value:
                return None
        setattr(self, what, value)
        self._fit_codec()
        if what == "times":
            self.settle()
        self.changed.emit()
        return None

    def _chosen(self) -> list[Entry]:
        return [e for e in self.entries if e.on and e.usable]

    def _why(self) -> str:
        if not self.entries:
            return "Add videos first"
        if any(e.info is None and not e.error for e in self.entries):
            return "The videos are still being read"
        if not self._chosen():
            return "No video is chosen"
        trouble = targets.place_trouble(Path(self.folder) / "x")
        return trouble.rstrip(".")

    @Slot(result=bool)
    def submit(self) -> bool:
        if self._why():
            return False
        s, q, group = self.s, self.s.work.queue, uuid.uuid4().hex[:8]
        chosen, settings = self._chosen(), self.settings()
        taken = q.targets()
        before, q.held = q.held, q.held or "Adding a batch."
        for e in chosen:
            target = batch.target(e, Path(self.folder), self.names, self.suffix, settings, taken)
            taken.add(targets.key(target))
            q.add(Task("export", f"Export “{target.name}”", e.project_id, e.path.name, ranges=[(0, len(e.index))],
                       target=str(target), need=batch.size_of(e, settings), batch=group,
                       codec=e.info.codec), self._project(e))
        q.held = before
        s.store.setValue("export_folder", self.folder)
        s.prefs.set("export_last", {**s.prefs.get("export_last"), "suffix": self.suffix, "encoder": self.encoder,
                                    "quality": self.quality, "subtitles": self.subtitles})
        s.prefs.set("export_folders", [self.folder, *(f for f in s.prefs.get("export_folders")
                                                      if f != self.folder)][:8])
        self.entries = [e for e in self.entries if e not in chosen]
        self.current, self.picture, self.mask = -1, None, None
        q.next()
        s.say(f"{len(chosen)} video{'' if len(chosen) == 1 else 's'} added to the queue.", action="queue",
              button="Show", kind="done")
        self.changed.emit()
        return True

    # -- for the sheet
    def _list(self) -> list[dict]:
        out = []
        for e in self.entries:
            worst = next((level for level, _ in e.notes), "")
            state = "bad" if e.error or worst == NO else "reading" if e.info is None else "warn" if worst == WARN else \
                "good" if e.seen else "new"
            out.append({"name": e.path.name, "path": str(e.path), "on": e.on, "usable": e.usable, "state": state,
                        "seen": e.seen, "facts": batch.facts(e.info, e.index) if e.info else e.error or "Reading…"})
        return out

    def _sheet(self) -> dict:
        e, chosen = self._entry(), self._chosen()
        need = sum(batch.size_of(x, self.settings()) for x in chosen)
        try:
            space = shutil.disk_usage(self.folder).free if self.folder else 0
        except OSError:
            space = 0
        unseen = sum(not x.seen for x in chosen)
        tasks = [t for t in self.s.work.queue.tasks if e and t.project_id == e.project_id]
        busy = next((t for t in tasks if t.state not in OVER), None)
        sample = ""
        if chosen:
            name = batch.target(chosen[0], Path(self.folder or "."), self.names, self.suffix, self.settings(),
                                self.s.work.queue.targets())
            sample = name.name
        return {
            "current": self.current, "at": self.at, "cleaned": self._cleaned,
            "time": f"{e.index.time(self.frame()):.2f} s, frame {self.frame() + 1:,}" if e and e.index else "",
            "notes": [{"level": level, "text": text} for level, text in e.notes] if e else [],
            "error": e.error if e else "", "usable": bool(e and e.usable), "moved": bool(e and e.shift != (0, 0)),
            "shift": f"{e.shift[0]:+d}, {e.shift[1]:+d}" if e else "",
            "busy": "" if busy is None else "Waiting for its turn…" if busy.state == "waiting" else "Being made…",
            "failed": next((f"{t.error} {t.hint}" for t in tasks if t.state == "failed"), ""),
            "timed": len(self.pattern.timed()) if self.pattern else 0,
            "areas": len(self.pattern.layers) if self.pattern else 0,
            "folder": self.folder, "names": self.names, "sample": sample,
            "suffix": self.suffix, "encoder": self.encoder, "quality": self.quality, "times": self.times,
            "subtitles": self.subtitles,
            "suffixes": [{"id": k, "name": v} for k, v in SUFFIXES.items()],
            "encoders": [{"id": "", "name": "Like each video"}] + [{"id": x.id, "name": x.label}
                                                                   for x in self._codecs()],
            "qualities": [{"id": k, "name": v} for k, v in QUALITY_LABELS.items()],
            "count": len(chosen), "unseen": unseen, "why": self._why(),
            "space": f"about {size_text(need)}{f' of {space / 1e9:,.0f} GB free' if space else ''}" if chosen else "",
            "tight": bool(chosen and space and need > space)}

    videos = Property("QVariantList", _list, notify=changed)
    sheet = Property("QVariantMap", _sheet, notify=changed)


class Sample(QQuickPaintedItem):
    """The sample picture with the areas on it."""

    changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.batch: Batch | None = None

    def _set(self, b) -> None:
        if b is not None and b is not self.batch:
            self.batch = b
            b.pictured.connect(self._new)
            self.changed.emit()

    def _new(self) -> None:
        self.changed.emit()
        self.update()

    def _place(self) -> QRectF:
        image = self.batch.picture if self.batch else None
        if image is None or not self.width():
            return QRectF()
        by = min(self.width() / image.width(), self.height() / image.height())
        w, h = image.width() * by, image.height() * by
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    def geometryChange(self, new, old) -> None:  # noqa: N802
        super().geometryChange(new, old)
        self.changed.emit()

    def paint(self, p: QPainter) -> None:
        p.fillRect(QRectF(0, 0, self.width(), self.height()), color("viewport"))
        b, place = self.batch, self._place()
        if b is None or place.isEmpty():
            return
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(place, b.picture)
        if b.mask is not None:
            x, y = b.offset()
            p.setClipRect(place, Qt.ClipOperation.IntersectClip)
            p.drawImage(place.translated(x * place.width(), y * place.height()), b.mask)

    source = Property(QObject, lambda s: s.batch, _set, notify=changed)
    picture = Property(QRectF, _place, notify=changed)
    shows = Property(str, lambda s: (s.batch.shows if s.batch and s.batch.picture is not None else ""), notify=changed)
