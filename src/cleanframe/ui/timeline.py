"""The scrubber: playhead, removal range with draggable ends, and which part has a finished preview."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from ..media import FrameIndex
from . import theme

EDGE = 14


def clock(seconds: float) -> str:
    whole = int(seconds)
    h, m, s = whole // 3600, whole // 60 % 60, whole % 60
    tail = f"{s:02d}.{int((seconds - whole) * 100):02d}"
    return f"{h}:{m:02d}:{tail}" if h else f"{m}:{tail}"


class Timeline(QWidget):
    sought = Signal(int)
    range_edit_started = Signal()
    range_changed = Signal(int, int)

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(56)
        self.setMouseTracking(True)
        self.setAccessibleName("Timeline")
        self.setToolTip("Click or drag to move through the video. Drag the red ends to set when removal happens.")
        self.index: FrameIndex | None = None
        self.position = 0
        self.start, self.stop = 0, 0
        self.ready: tuple[int, int] | None = None
        self.editable = True  # Whether the removal range can be dragged.
        self._drag = ""

    def open(self, index: FrameIndex) -> None:
        self.index, self.position, self.ready = index, 0, None
        self.set_range(0, len(index))

    def set_position(self, i: int) -> None:
        self.position = i
        self.update()

    def set_range(self, start: int, stop: int) -> None:
        self.start, self.stop = start, stop
        self.update()

    def set_ready(self, ready: tuple[int, int] | None) -> None:
        self.ready = ready
        self.update()

    def _x(self, i: int) -> float:
        return EDGE + (self.width() - 2 * EDGE) * self.index.time(i) / max(self.index.duration, 1e-9)

    def _frame(self, x: float) -> int:
        share = min(max((x - EDGE) / max(1, self.width() - 2 * EDGE), 0.0), 1.0)
        return self.index.at_time(share * self.index.duration)

    def paintEvent(self, _event) -> None:
        if self.index is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        track = QRectF(EDGE, 26, self.width() - 2 * EDGE, 14)
        p.setBrush(QColor(theme.RAISED))
        p.drawRoundedRect(track, 4, 4)
        a, b = self._x(self.start), self._x(self.stop)
        red = QColor(*theme.MASK)
        p.setBrush(QColor(red.red(), red.green(), red.blue(), 110))
        p.drawRoundedRect(QRectF(a, 26, max(3, b - a), 14), 4, 4)
        if self.ready:
            p.setBrush(QColor(theme.GOOD))
            p.drawRect(QRectF(self._x(self.ready[0]), 42, max(3, self._x(self.ready[1]) - self._x(self.ready[0])), 4))
        p.setBrush(red)
        for x in (a, b):
            p.drawRoundedRect(QRectF(x - 4, 22, 8, 22), 3, 3)
        p.setPen(QColor(theme.MUTED))
        step = self._tick()
        t = 0.0
        while t <= self.index.duration + 1e-6:
            x = EDGE + (self.width() - 2 * EDGE) * t / max(self.index.duration, 1e-9)
            p.drawLine(QPointF(x, 16), QPointF(x, 20))
            if x < self.width() - 50:
                p.drawText(QPointF(x + 4, 17), clock(t).split(".")[0] if step >= 1 else clock(t))
            t += step
        x = self._x(self.position)
        p.setPen(QPen(QColor(theme.TEXT), 2))
        p.drawLine(QPointF(x, 18), QPointF(x, 50))
        p.setBrush(QColor(theme.TEXT))
        p.drawPolygon(QPolygonF([QPointF(x - 5, 14), QPointF(x + 5, 14), QPointF(x, 21)]))

    def _tick(self) -> float:
        room = max(1, (self.width() - 2 * EDGE) / 90)
        for step in (0.1, 0.25, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1800, 3600):
            if self.index.duration / step <= room:
                return step
        return 7200

    def _handle(self, x: float, y: float) -> str:
        if y < 20 or not self.editable:
            return ""
        near = [(abs(self._x(self.start) - x), "start"), (abs(self._x(self.stop) - x), "stop")]
        distance, name = min(near)
        return name if distance < 8 else ""

    def mousePressEvent(self, event) -> None:
        if self.index is None or event.button() != Qt.MouseButton.LeftButton:
            return
        x, y = event.position().x(), event.position().y()
        self._drag = self._handle(x, y)
        if self._drag:
            self.range_edit_started.emit()
        else:
            self._drag = "seek"
            self.sought.emit(self._frame(x))

    def mouseMoveEvent(self, event) -> None:
        if self.index is None:
            return
        x, y = event.position().x(), event.position().y()
        if not self._drag:
            self.setCursor(Qt.CursorShape.SizeHorCursor if self._handle(x, y) else Qt.CursorShape.PointingHandCursor)
            return
        i = self._frame(x)
        if self._drag == "seek":
            self.sought.emit(i)
        elif self._drag == "start":
            self.range_changed.emit(min(i, self.stop - 1), self.stop)
            self.sought.emit(min(i, self.stop - 1))
        else:
            self.range_changed.emit(self.start, max(i + 1, self.start + 1))
            self.sought.emit(max(i, self.start))

    def mouseReleaseEvent(self, _event) -> None:
        self._drag = ""
