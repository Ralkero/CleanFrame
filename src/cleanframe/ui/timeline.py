"""The scrubber: playhead, removal range with draggable ends, and a bar that shows which parts are finished."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QToolTip, QWidget

from ..media import FrameIndex
from . import theme
from .results import FULL, NOTHING, PART

EDGE = 14
BAR = 46  # Where the coverage bar begins.
BUSY, FAILED = 10, 11
LOOK = {  # Colour, height and pattern all differ, so colour alone is never needed to tell them apart.
    NOTHING: ("#5b636f", 3, Qt.BrushStyle.SolidPattern, "not rendered"),
    PART: (theme.WARN, 6, Qt.BrushStyle.Dense4Pattern, "partly rendered"),
    FULL: (theme.GOOD, 9, Qt.BrushStyle.SolidPattern, "finished"),
    BUSY: (theme.ACCENT, 9, Qt.BrushStyle.BDiagPattern, "being rendered now"),
    FAILED: ("#ef5b5b", 9, Qt.BrushStyle.DiagCrossPattern, "failed or damaged"),
}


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
        self.setFixedHeight(62)
        self.setMouseTracking(True)
        self.setAccessibleName("Timeline")
        self.index: FrameIndex | None = None
        self.position = 0
        self.start, self.stop = 0, 0
        self.coverage: list[tuple[int, int, int]] = []  # Start, stop and level.
        self.marks: list[tuple[int, int, int]] = []  # The same, drawn on top: being rendered, or failed.
        self.previews: list[tuple[int, int]] = []
        self.describe = lambda i: ""  # More about one frame, for the tooltip.
        self._bar: QPixmap | None = None
        self.editable = True  # Whether the removal range can be dragged.
        self._drag = ""

    def open(self, index: FrameIndex) -> None:
        self.index, self.position = index, 0
        self.set_coverage([], [], [])
        self.set_range(0, len(index))

    def set_position(self, i: int) -> None:
        self.position = i
        self.update()

    def set_range(self, start: int, stop: int) -> None:
        self.start, self.stop = start, stop
        self.update()

    def set_coverage(self, coverage: list, marks: list, previews: list) -> None:
        if (coverage, marks, previews) != (self.coverage, self.marks, self.previews) or self._bar is None:
            self.coverage, self.marks, self.previews = list(coverage), list(marks), list(previews)
            self._bar = None
            self.update()

    def level(self, i: int) -> int:
        """What the bar shows at a frame. 0 where nothing is removed."""
        return next((v for part in (self.marks, self.coverage) for a, b, v in part if a <= i < b), 0)

    def _draw_bar(self) -> QPixmap:
        """The coverage bar as a picture, made again only when it or the width changes, not on every repaint."""
        ratio = self.devicePixelRatioF()
        out = QPixmap(round(self.width() * ratio), round((self.height() - BAR + 6) * ratio))
        out.setDevicePixelRatio(ratio)
        out.fill(Qt.GlobalColor.transparent)
        p = QPainter(out)
        p.setPen(Qt.PenStyle.NoPen)
        for a, b, level in [*self.coverage, *self.marks]:
            colour, height, pattern, _ = LOOK[level]
            x = self._x(a)
            area = QRectF(x, 6, max(2.0, self._x(b) - x), height)
            if pattern != Qt.BrushStyle.SolidPattern:
                p.fillRect(area, QColor(colour).darker(260))
            p.fillRect(area, QBrush(QColor(colour), pattern))
        p.setPen(QPen(QColor(theme.TEXT), 1))
        for a, b in self.previews:  # Small brackets around every preview that was asked for.
            x, y = self._x(a), self._x(b)
            for edge, inward in ((x, 3), (y, -3)):
                p.drawLine(QPointF(edge, 1), QPointF(edge, 5))
                p.drawLine(QPointF(edge, 1), QPointF(edge + inward, 1))
        p.end()
        return out

    def resizeEvent(self, _event) -> None:
        self._bar = None

    def event(self, event) -> bool:
        if event.type() == event.Type.ToolTip and self.index is not None:
            i = self._frame(event.pos().x())
            text = "Click or drag to move through the video. Drag the red ends to set when removal happens."
            if event.pos().y() >= BAR - 6:
                level = self.level(i)
                text = f"{clock(self.index.time(i))}: " + (LOOK[level][3] if level else "nothing to remove here")
                text += f"\n{more}" if (more := self.describe(i)) else ""
            QToolTip.showText(event.globalPos(), text, self)
            return True
        return super().event(event)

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
        if self._bar is None:
            self._bar = self._draw_bar()
        p.drawPixmap(QPointF(0, BAR - 6), self._bar)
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
        p.drawLine(QPointF(x, 18), QPointF(x, 57))
        p.setBrush(QColor(theme.TEXT))
        p.drawPolygon(QPolygonF([QPointF(x - 5, 14), QPointF(x + 5, 14), QPointF(x, 21)]))

    def _tick(self) -> float:
        room = max(1, (self.width() - 2 * EDGE) / 90)
        for step in (0.1, 0.25, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1800, 3600):
            if self.index.duration / step <= room:
                return step
        return 7200

    def _handle(self, x: float, y: float) -> str:
        if not 20 <= y < BAR - 2 or not self.editable:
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
