"""The picture: shows frames, takes brush strokes, and compares before with after."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPolygonF, QTransform
from PySide6.QtWidgets import QWidget

from ..desk.marks import ALPHA, CORE, FLAG, OTHER, PAINT, PROTECTED, Marks
from ..masks import MaskDocument, draw
from ..media import MediaInfo
from . import theme
from .player import Shown

EXPANSION, FEATHER, PROTECTION = (255, 154, 61), (255, 224, 74), (69, 214, 176)
ORIGINAL, CLEANED, SPLIT = "original", "cleaned", "split"


class Viewport(QWidget):
    edited = Signal()  # The mask changed.
    edit_started = Signal()
    zoomed = Signal(float)
    brush_changed = Signal(int)
    polygon_active = Signal(bool)
    refused = Signal()  # Someone tried to paint on a locked area.

    def __init__(self) -> None:
        super().__init__()
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setMinimumSize(320, 200)
        self.setAccessibleName("Video picture. Paint here to mark what to remove.")
        self.info: MediaInfo | None = None
        self.document: MaskDocument | None = None
        self.shown: Shown | None = None
        self.tool = "brush"
        self.brush = 40
        self.mask_opacity = 0.5
        self.mask_visible = True
        self.mode = CLEANED
        self.split = 0.5
        self.locked = False  # The current area must not be painted on.
        self._settled: set[str] = set()  # Areas whose paint is hidden because their repair is on screen.
        self._zoom = 0.0  # 0 means fit.
        self._pan = QPointF()
        self._drag: str | None = None
        self._last = QPointF()
        self._start = QPointF()
        self._polygon: list[QPointF] = []
        self._mouse: QPointF | None = None
        self._marks = Marks()
        self._overlay: np.ndarray | None = None
        self._overlay_image: QImage | None = None

    # -- content
    def open(self, info: MediaInfo, document: MaskDocument) -> None:
        self.info, self.shown = info, None
        self._zoom, self._pan, self._polygon = 0.0, QPointF(), []
        self.set_document(document)

    def set_document(self, document: MaskDocument) -> None:
        self.document = document
        self._overlay = np.zeros((document.height, document.width, 4), np.uint8)
        self._overlay_image = QImage(self._overlay.data, document.width, document.height, document.width * 4,
                                     QImage.Format.Format_ARGB32_Premultiplied)
        self.refresh_mask()

    def set_shown(self, shown: Shown) -> None:
        self.shown = shown
        self._settle()
        self.update()

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self._settle()
        self.update()

    def _settle(self) -> None:
        done = set(self.shown.done) if self.shown and self.mode != ORIGINAL else set()
        if done != self._settled:
            self._settled = done
            self.refresh_mask()

    def refresh_mask(self, area: tuple[int, int, int, int] | None = None) -> None:
        """Redraw the coloured overlay, only where it can have changed. Red is the paint; orange and yellow are what
        expansion and the soft edge add to it."""
        if self.document is None:
            return
        x, y, w, h = self._marks.update(self.document, area, self._settled)
        if w and h:
            part = np.s_[y : y + h, x : x + w]
            out, marks = self._overlay[part], self._marks.data[part]
            out[:] = 0
            soft = marks[..., ALPHA] > 0
            out[marks[..., FLAG] == OTHER] = (*theme.MASK_OTHER[::-1], 255)
            share = 0.45 + 0.4 * marks[soft][:, ALPHA, None] / 255
            out[soft] = np.concatenate([np.array(FEATHER[::-1]) * share, 255 * share], axis=1)
            out[marks[..., CORE] > 0] = (*EXPANSION[::-1], 255)
            out[marks[..., PAINT] > 0] = (*theme.MASK[::-1], 255)
            out[marks[..., FLAG] == PROTECTED] = (*PROTECTION[::-1], 255)
        if area:
            self.update(self.transform().mapRect(QRectF(x, y, w, h)).toAlignedRect().adjusted(-3, -3, 3, 3))
        else:
            self.update()

    # -- geometry
    def _display_size(self) -> tuple[int, int]:
        return self.info.display_size

    def fit_zoom(self) -> float:
        w, h = self._display_size()
        return min((self.width() - 24) / w, (self.height() - 24) / h)

    @property
    def zoom(self) -> float:
        return self._zoom or self.fit_zoom()

    def transform(self) -> QTransform:
        """Video pixels to widget pixels, including rotation and non-square pixels."""
        info, z = self.info, self.zoom
        t = QTransform()
        t.translate(self.width() / 2 + self._pan.x(), self.height() / 2 + self._pan.y())
        t.scale(z, z)
        t.rotate(-info.rotation)
        t.scale(info.sar[0] / info.sar[1], 1)
        t.translate(-info.width / 2, -info.height / 2)
        return t

    def to_video(self, p: QPointF) -> QPointF:
        return self.transform().inverted()[0].map(p)

    def fit(self) -> None:
        self._zoom, self._pan = 0.0, QPointF()
        self.update()
        if self.info:
            self.zoomed.emit(self.zoom)

    def set_zoom(self, zoom: float, around: QPointF | None = None) -> None:
        if self.info is None:
            return
        around = around or QPointF(self.width() / 2, self.height() / 2)
        fixed = self.to_video(around)
        self._zoom = min(max(zoom, min(0.05, self.fit_zoom())), 32.0)
        self._pan += around - self.transform().map(fixed)
        self.update()
        self.zoomed.emit(self.zoom)

    # -- drawing
    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#0e1013"))
        if self.info is None or self.shown is None:
            return
        t = self.transform()
        frame = QRectF(0, 0, self.info.width, self.info.height)
        on_screen = t.mapRect(frame)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, self.zoom < 3)
        painter.setTransform(t)
        cleaned = self.shown.cleaned
        if self.mode == ORIGINAL or cleaned is None:
            painter.drawImage(frame, self.shown.original)
        else:
            painter.drawImage(frame, cleaned)
            if self.mode == SPLIT:
                painter.resetTransform()
                painter.setClipRect(QRectF(on_screen.x(), on_screen.y(), on_screen.width() * self.split,
                                           on_screen.height()))
                painter.setTransform(t)
                painter.drawImage(frame, self.shown.original)
                painter.setClipping(False)
        if self.mask_visible and self._overlay_image is not None:
            painter.setOpacity(self.mask_opacity)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawImage(frame, self._overlay_image)
            painter.setOpacity(1)
        painter.resetTransform()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.mode == SPLIT and cleaned is not None:
            self._draw_split(painter, on_screen)
        elif cleaned is not None:
            self._label(painter, on_screen.topLeft() + QPointF(10, 10),
                        "Original" if self.mode == ORIGINAL else "Partly cleaned" if self.shown.pending else "Cleaned")
        self._draw_tool(painter, t)

    def _draw_split(self, painter: QPainter, area: QRectF) -> None:
        x = area.x() + area.width() * self.split
        painter.setPen(QPen(QColor(255, 255, 255, 220), 2))
        painter.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))
        middle = QPointF(x, min(max(area.center().y(), 24), self.height() - 24))
        painter.setBrush(QColor(theme.ACCENT))
        painter.drawEllipse(middle, 13, 13)
        painter.setPen(QPen(QColor("#08131f"), 2))
        for s in (-1, 1):
            painter.drawPolyline([middle + QPointF(s * 3, -4), middle + QPointF(s * 7, 0), middle + QPointF(s * 3, 4)])
        self._label(painter, area.topLeft() + QPointF(10, 10), "Original")
        self._label(painter, area.topRight() + QPointF(-82, 10), "Cleaned")

    def _label(self, painter: QPainter, at: QPointF, text: str) -> None:
        at = QPointF(max(at.x(), 10), max(at.y(), 10))
        box = QRectF(at.x(), at.y(), painter.fontMetrics().horizontalAdvance(text) + 20, 24)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 165))
        painter.drawRoundedRect(box, 5, 5)
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def _draw_tool(self, painter: QPainter, t: QTransform) -> None:
        pen = QPen(QColor(255, 255, 255), 1.5)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if self._polygon:
            points = [t.map(p) for p in self._polygon]
            path = QPainterPath(points[0])
            for p in points[1:]:
                path.lineTo(p)
            if self._mouse:
                path.lineTo(self._mouse)
            painter.drawPath(path)
            for p in points:
                painter.fillRect(QRectF(p.x() - 3, p.y() - 3, 6, 6), QColor(theme.ACCENT))
        elif self._drag == "rect" and self._mouse:
            corners = QRectF(self._start, self.to_video(self._mouse)).normalized()
            painter.drawPolygon(t.map(QPolygonF(corners)))
        elif self._mouse and self.tool in ("brush", "eraser") and not self.locked and self._drag != "pan":
            # Drawn where the brush sits on the pixel grid and in the video's own proportions, so it shows what will be
            # painted, also when pixels are not square.
            middle = QPointF(*draw.spot(self.to_video(self._mouse).toTuple(), self.brush))
            for colour, extra in ((QColor(0, 0, 0, 160), 1.5), (QColor(255, 255, 255), 0)):
                painter.setPen(QPen(colour, 1.5))
                r = self.brush / 2
                box = t.mapRect(QRectF(middle.x() - r, middle.y() - r, 2 * r, 2 * r))
                painter.drawEllipse(box.adjusted(-extra, -extra, extra, extra))

    # -- tools
    def set_tool(self, tool: str) -> None:
        self.cancel_polygon()
        self.tool = tool
        self._cursor()
        self.update()

    def set_brush(self, size: int) -> None:
        size = min(max(size, 1), 600)
        if size != self.brush:
            self.brush = size
            self.brush_changed.emit(size)
            self.update()

    def cancel_polygon(self) -> bool:
        had = bool(self._polygon)
        self._polygon = []
        if had:
            self.polygon_active.emit(False)
            self.update()
        return had

    def finish_polygon(self) -> None:
        points = [(p.x(), p.y()) for p in self._polygon]
        self.cancel_polygon()
        if len(points) >= 3:
            self.edit_started.emit()
            self.refresh_mask(self.document.polygon(points))
            self.edited.emit()

    def _cursor(self) -> None:
        shapes = {"pan": Qt.CursorShape.OpenHandCursor, "rect": Qt.CursorShape.CrossCursor,
                  "polygon": Qt.CursorShape.CrossCursor}
        if self.locked and self.tool != "pan":
            self.setCursor(Qt.CursorShape.ArrowCursor)
        else:
            self.setCursor(shapes.get(self.tool, Qt.CursorShape.BlankCursor))

    def set_locked(self, locked: bool) -> None:
        self.locked = locked
        self.cancel_polygon()
        self._cursor()

    def _near_split(self, p: QPointF) -> bool:
        if self.mode != SPLIT or not self.shown or not self.shown.cleaned:
            return False
        area = self.transform().mapRect(QRectF(0, 0, self.info.width, self.info.height))
        return abs(p.x() - area.x() - area.width() * self.split) < 12

    # -- mouse
    def mousePressEvent(self, event) -> None:
        if self.info is None:
            return
        p = event.position()
        self._last = p
        if event.button() == Qt.MouseButton.MiddleButton or (
                event.button() == Qt.MouseButton.LeftButton and self.tool == "pan" and not self._near_split(p)):
            self._drag = "pan"
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        if event.button() == Qt.MouseButton.RightButton and self._polygon:
            self.finish_polygon()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self._near_split(p):
            self._drag = "split"
            return
        if self.document is None:
            return
        if self.locked:
            self.refused.emit()
            return
        self._start = self.to_video(p)
        if self.tool in ("brush", "eraser"):
            self._drag = "paint"
            self.edit_started.emit()
            if self.document.layer.id in self._settled:  # Its repair is on screen; show the paint while painting.
                self._settled.discard(self.document.layer.id)
                self.refresh_mask()
            self._paint([self._start])
        elif self.tool == "rect":
            self._drag = "rect"
        elif self.tool == "polygon":
            if len(self._polygon) >= 3 and (self.transform().map(self._polygon[0]) - p).manhattanLength() < 12:
                self.finish_polygon()
            else:
                self._polygon.append(self._start)
                self.polygon_active.emit(True)
                self.update()

    def _paint(self, points: list[QPointF]) -> None:
        area = self.document.stroke([(p.x(), p.y()) for p in points], self.brush, self.tool == "eraser")
        self.refresh_mask(area)

    def mouseMoveEvent(self, event) -> None:
        if self.info is None:
            return
        p = event.position()
        self._mouse = p
        if self._drag == "pan":
            self._pan += p - self._last
            if not self._zoom:
                self._zoom = self.fit_zoom()
        elif self._drag == "split":
            area = self.transform().mapRect(QRectF(0, 0, self.info.width, self.info.height))
            self.split = min(max((p.x() - area.x()) / area.width(), 0.0), 1.0)
        elif self._drag == "paint":
            self._paint([self.to_video(self._last), self.to_video(p)])
        elif self._near_split(p):
            self.setCursor(Qt.CursorShape.SplitHCursor)
        else:
            self._cursor()
        self._last = p
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        drag, self._drag = self._drag, None
        if drag == "rect":
            a, b = self._start, self.to_video(event.position())
            if abs(a.x() - b.x()) > 1 and abs(a.y() - b.y()) > 1:
                self.edit_started.emit()
                self.refresh_mask(self.document.rectangle(a.x(), a.y(), b.x(), b.y()))
                self.edited.emit()
        elif drag == "paint":
            self.edited.emit()
        self._cursor()
        self.update()

    def mouseDoubleClickEvent(self, event) -> None:
        if self.tool == "polygon" and self._polygon:
            self.finish_polygon()
        else:
            self.mousePressEvent(event)

    def leaveEvent(self, _event) -> None:
        self._mouse = None
        self.update()

    def wheelEvent(self, event) -> None:
        if self.info is None:
            return
        steps = event.angleDelta().y() / 120
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier or event.modifiers() & Qt.KeyboardModifier.AltModifier:
            steps = steps or event.angleDelta().x() / 120
            self.set_brush(round(self.brush * 1.15**steps + (1 if steps > 0 else -1)))
        else:
            self.set_zoom(self.zoom * 1.2**steps, event.position())

    def resizeEvent(self, _event) -> None:
        if self.info:
            self.zoomed.emit(self.zoom)

