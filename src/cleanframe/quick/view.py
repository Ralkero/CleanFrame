"""Where the picture is on the item, and how it is shown. The drawing and the brush both ask here.

Three kinds of coordinates: *video* pixels as decoded, where masks live; *display* units, which are the picture turned
upright and with square pixels; and *item* points of the window.
"""

from __future__ import annotations

import struct

from PySide6.QtCore import Property, QObject, QPointF, QRectF, Signal, Slot
from PySide6.QtGui import QTransform

from ..media import MediaInfo

MODES = {"original": 0, "cleaned": 1, "split": 2, "stack": 3, "side": 4, "difference": 5}
MASKS = {"none": -1, "all": 0, "paint": 1, "expanded": 2, "feather": 3, "effective": 4, "blend": 5, "protected": 6}
PARTS = 16  # As many repaired parts as the shader takes.
EDGE = 10  # Points left free around a picture that is fitted.
MOST = 64.0


def upright(info: MediaInfo) -> QTransform:
    """Video pixels to display units."""
    w, h = info.display_size
    t = QTransform()
    t.translate(w / 2, h / 2)
    t.rotate(-info.rotation)
    t.scale(info.sar[0] / info.sar[1], 1)
    t.translate(-info.width / 2, -info.height / 2)
    return t


class View(QObject):
    changed = Signal()  # Place, size or mode.
    looked = Signal()  # Another way to look at it: comparison, masks, difference.
    pointed = Signal()  # The pointer or the magnifier moved.

    def __init__(self) -> None:
        super().__init__()
        self.info: MediaInfo | None = None
        self.w, self.h, self.ratio = 100.0, 100.0, 1.0
        self._zoom, self.fitted = 1.0, True
        self.center = QPointF()  # In display units.
        self.size = (16, 9)
        self.to_display, self.from_display = QTransform(), QTransform()
        self._mode, self._masks, self._split, self._held = "cleaned", "all", 0.5, False
        self.gain = 4.0
        self.pointer: QPointF | None = None  # On the item.
        self._lens, self.lens_zoom, self.lens_size, self.lens_docked, self.lens_grid = False, 4.0, 220.0, False, True

    def open(self, info: MediaInfo | None) -> None:
        self.info = info
        self.size = info.display_size if info else (16, 9)
        self.to_display = upright(info) if info else QTransform()
        self.from_display = self.to_display.inverted()[0]
        self._held = False
        self.fit()

    # -- place
    @property
    def pane(self) -> float:
        """The width that one picture has."""
        return self.w / 2 if self.mode == "side" else self.w

    def fit_zoom(self) -> float:
        return max(0.001, min((self.pane - 2 * EDGE) / self.size[0], (self.h - 2 * EDGE) / self.size[1]))

    @Slot(float, float, float)
    def resize(self, w: float, h: float, ratio: float) -> None:
        if (w, h, ratio) != (self.w, self.h, self.ratio) and w > 0 and h > 0:
            self.w, self.h, self.ratio = w, h, ratio
            self._settle()

    def _settle(self) -> None:
        if self.fitted:
            self._zoom = self.fit_zoom()
            self.center = QPointF(self.size[0] / 2, self.size[1] / 2)
        else:
            self.center = QPointF(min(max(self.center.x(), 0.0), self.size[0]),
                                  min(max(self.center.y(), 0.0), self.size[1]))
        self.changed.emit()

    @Slot()
    def fit(self) -> None:
        self.fitted = True
        self._settle()

    @Slot()
    def actual(self) -> None:
        """One display unit on one pixel of the screen."""
        self.zoom_to(1 / self.ratio)

    def zoom_to(self, zoom: float, x: float | None = None, y: float | None = None) -> None:
        """Keeps what is at item position ``x, y`` where it is; without one, the middle."""
        x, y = self.pane / 2 if x is None else self._in_pane(x), self.h / 2 if y is None else y
        there = self.shown_at(x, y)
        self._zoom = min(MOST / self.ratio, max(min(self.fit_zoom(), 1 / self.ratio) * 0.5, zoom))
        self.fitted = False
        self.center = QPointF(there.x() - (x - self.pane / 2) / self._zoom, there.y() - (y - self.h / 2) / self._zoom)
        self._settle()

    @Slot(float, float, float)
    def zoomBy(self, factor: float, x: float, y: float) -> None:  # noqa: N802
        self.zoom_to(self._zoom * factor, x, y)

    @Slot(float)
    def step(self, factor: float) -> None:
        self.zoom_to(self._zoom * factor)

    @Slot(float)
    def setPercent(self, percent: float) -> None:  # noqa: N802
        self.zoom_to(percent / 100 / self.ratio)

    @Slot(float, float)
    def pan(self, dx: float, dy: float) -> None:
        if self.fitted and max(abs(dx), abs(dy)) > 0:
            self.fitted = False
        self.center = QPointF(self.center.x() - dx / self._zoom, self.center.y() - dy / self._zoom)
        self._settle()

    def show_rect(self, x: float, y: float, w: float, h: float) -> None:
        """Bring a rectangle of video pixels into view, with room around it."""
        r = self.to_display.mapRect(QRectF(x, y, w, h))
        self._zoom = min(8 / self.ratio, max(self.fit_zoom(), min(self.pane / r.width(), self.h / r.height()) * 0.7))
        self.fitted = self._zoom <= self.fit_zoom() * 1.001
        self.center = r.center()
        self._settle()

    # -- converting
    def _in_pane(self, x: float) -> float:
        return x - self.pane if self.mode == "side" and x >= self.pane else x

    def origin(self) -> QPointF:
        """The display position at the item's left top corner."""
        x, y = self.center.x() - self.pane / 2 / self._zoom, self.center.y() - self.h / 2 / self._zoom
        step = 1 / (self._zoom * self.ratio)
        if abs(step - 1) < 1e-6 or (step < 1 and abs(1 / step - round(1 / step)) < 1e-6):
            x, y = round(x / step) * step, round(y / step) * step  # Whole pixels stay whole, so nothing is blurred.
        return QPointF(x, y)

    def shown_at(self, x: float, y: float) -> QPointF:
        o = self.origin()
        return QPointF(o.x() + x / self._zoom, o.y() + y / self._zoom)

    def video_at(self, x: float, y: float) -> tuple[float, float]:
        return self.from_display.map(self.shown_at(self._in_pane(x), y)).toTuple()

    def item_at(self, x: float, y: float, near: float | None = None) -> QPointF:
        """Where a video position is on the item. ``near`` says which of two pictures is meant."""
        p, o = self.to_display.map(QPointF(x, y)), self.origin()
        shift = self.pane if near is not None and self.mode == "side" and near >= self.pane else 0.0
        return QPointF((p.x() - o.x()) * self._zoom + shift, (p.y() - o.y()) * self._zoom)

    def frame_rect(self) -> QRectF:
        o = self.origin()
        return QRectF(-o.x() * self._zoom, -o.y() * self._zoom, self.size[0] * self._zoom, self.size[1] * self._zoom)

    def brush_box(self, spot: tuple[float, float], size: float, near: float) -> QRectF:
        """The rectangle on the item that a round brush at a video position covers."""
        a = self.item_at(spot[0] - size / 2, spot[1] - size / 2, near)
        b = self.item_at(spot[0] + size / 2, spot[1] + size / 2, near)
        return QRectF(a, b).normalized()

    # -- what is shown
    @property
    def mode(self) -> str:
        return "original" if self._held else self._mode

    def _set_mode(self, mode: str) -> None:
        if mode in MODES and mode != self._mode:
            self._mode = mode
            self._settle()
            self.looked.emit()

    def _set_masks(self, masks: str) -> None:
        if masks in MASKS and masks != self._masks:
            self._masks = masks
            self.changed.emit()
            self.looked.emit()

    @Slot(bool)
    def hold(self, on: bool) -> None:
        """Show the original for a moment. Everything else stays, so letting go brings back exactly what was there."""
        if on != self._held:
            self._held = on
            self._settle()
            self.looked.emit()

    def _set_split(self, at: float) -> None:
        self._split = min(1.0, max(0.0, at))
        self.changed.emit()

    @Slot(float)
    def setGain(self, gain: float) -> None:  # noqa: N802
        self.gain = min(64.0, max(1.0, gain))
        self.changed.emit()

    # -- the magnifier
    lens_tool = False

    def point(self, x: float | None, y: float = 0.0) -> None:
        self.pointer = None if x is None else QPointF(x, y)
        self.pointed.emit()

    def set_lens(self, on: bool | None = None, zoom: float | None = None, docked: bool | None = None,
                 grid: bool | None = None) -> None:
        self._lens = self._lens if on is None else on
        self.lens_zoom = zoom or self.lens_zoom
        self.lens_docked = self.lens_docked if docked is None else docked
        self.lens_grid = self.lens_grid if grid is None else grid
        self.pointed.emit()
        self.looked.emit()

    def take_lens(self, on: bool) -> None:
        """The magnifier as a tool shows it, too, for as long as that is chosen."""
        if on != self.lens_tool:
            self.lens_tool = on
            self.pointed.emit()

    def lens_shown(self) -> bool:
        return bool((self._lens or self.lens_tool) and self.info and self.pointer is not None)

    def lens_box(self) -> QRectF:
        """Beside the pointer, never under it; docked, in the corner that is farther away."""
        if not self.lens_shown():
            return QRectF()
        size, p, gap = min(self.lens_size, self.w * 0.45, self.h * 0.6), self.pointer, 30
        if self.lens_docked:
            x = 12 if p.x() > self.w / 2 else self.w - size - 12
            y = 12
        else:
            x = p.x() + gap if p.x() + gap + size < self.w else p.x() - gap - size
            y = p.y() + gap if p.y() + gap + size < self.h else p.y() - gap - size
        x, y = min(max(4.0, x), self.w - size - 4), min(max(4.0, y), self.h - size - 4)
        return QRectF(round(x * self.ratio) / self.ratio, round(y * self.ratio) / self.ratio, size, size)

    # -- for the shader
    def values(self, video: tuple[int, int], yuv: tuple[float, ...], k: tuple[float, float], up: float, colors: list,
               masks_on: bool, originals: list) -> bytes:
        r, o = self.ratio, self.origin()
        step = 1 / (self._zoom * r)
        m, lens, mode = self.from_display, self.lens_box(), self.mode
        at = self.shown_at(self._in_pane(self.pointer.x()), self.pointer.y()) if self.lens_shown() else QPointF()
        lens_step = 1 / (self.lens_zoom)
        split = self._split * (self.h if mode == "stack" else self.w) * r
        n = len(originals)
        parts = [v for (a, _) in originals for v in _inside(a, video)]
        return struct.pack(
            "36f20f64f", o.x(), o.y(), step, up,
            *video, round(self.w * r), round(self.h * r),
            *self.size, MODES[mode], split,
            m.m11(), m.m21(), m.dx(), 0, m.m12(), m.m22(), m.dy(), 0,
            *yuv,
            *k, self.gain, MASKS[self._masks] if masks_on else -1,
            lens.center().x() * r, lens.center().y() * r, lens.width() / 2 * r, lens_step if self.lens_shown() else 0,
            at.x(), at.y(), float(self.lens_grid and self.lens_zoom >= 6), n,
            *(v for c in colors for v in c),
            *parts, *([0.0] * (4 * PARTS - len(parts))))

    # -- for QML
    zoom = Property(float, lambda s: s._zoom, notify=changed)
    percent = Property(float, lambda s: s._zoom * s.ratio * 100, notify=changed)
    isFitted = Property(bool, lambda s: s.fitted, notify=changed)  # noqa: N815
    picture = Property(QRectF, frame_rect, notify=changed)
    compare = Property(str, lambda s: s._mode, _set_mode, notify=looked)
    held = Property(bool, lambda s: s._held, notify=looked)
    masks = Property(str, lambda s: s._masks, _set_masks, notify=looked)
    split = Property(float, lambda s: s._split, _set_split, notify=changed)
    difference = Property(float, lambda s: s.gain, notify=changed)
    lens = Property(bool, lambda s: s._lens, lambda s, on: s.set_lens(on), notify=looked)
    lensBox = Property(QRectF, lens_box, notify=pointed)  # noqa: N815
    lensPower = Property(float, lambda s: s.lens_zoom, lambda s, z: s.set_lens(zoom=z), notify=looked)  # noqa: N815


def _inside(a, video: tuple[int, int]) -> tuple[float, float, float, float]:
    """A little smaller than what was copied, except at the border of the picture. See ``composite._around``."""
    return (a.x + 2 if a.x else 0, a.y + 2 if a.y else 0, a.x + a.w - 2 if a.x + a.w < video[0] else video[0],
            a.y + a.h - 2 if a.y + a.h < video[1] else video[1])
