"""Paints the timeline. One item for all of it, because hundreds of small ones made zooming slow in the prototype."""

from __future__ import annotations

from time import perf_counter

import numpy as np
from PySide6.QtCore import Property, QLineF, QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PySide6.QtQuick import QQuickPaintedItem

from ..desk.results import FULL, NOTHING, PART
from .playback import full_clock
from .theme import C

BUSY, FAILED = 8, 9


def color(name: str, alpha: float = 1.0) -> QColor:
    c = QColor(C.get(name, name))
    c.setAlphaF(alpha)
    return c


def font(size: int = 11, weight=QFont.Weight.Normal) -> QFont:
    f = QFont("Inter")
    f.setPixelSize(size)
    f.setWeight(weight)
    f.setFeature(QFont.Tag("tnum"), 1)  # All digits equally wide, so that numbers do not jump.
    return f


class Canvas(QQuickPaintedItem):
    given = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.studio = None
        self.took = 0.0  # Milliseconds for the last painting.
        self.painted = 0
        self.setOpaquePainting(True)
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)

    def _set(self, studio) -> None:
        if studio is not None and studio is not self.studio:
            self.studio = studio
            studio.line.canvas_changed.connect(self.update, Qt.ConnectionType.DirectConnection)
            studio.film.made.connect(self.update)
            studio.waves.made.connect(self.update)
            self.given.emit()

    source = Property(QObject, lambda s: s.studio, _set, notify=given)

    def paint(self, p: QPainter) -> None:
        begun = perf_counter()
        w, h = self.width(), self.height()
        p.fillRect(QRectF(0, 0, w, h), color("back"))
        s = self.studio
        if s is None or s.info is None:
            return
        line, lanes = s.line, s.line.lanes()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self._ruler(p, line, lanes, w)
        self._film(p, s, line, lanes, w)
        self._cover(p, s, line, lanes, w)
        self._wave(p, s, line, lanes, w)
        self._tracks(p, s, line, lanes, w)
        self._cuts(p, s, line, lanes, w)
        self._part(p, s, line, lanes, w)
        self._flags(p, s, line, lanes, w, h)
        self.took = 1000 * (perf_counter() - begun)
        self.painted += 1

    # -- parts
    def _ruler(self, p: QPainter, line, lanes, w: float) -> None:
        from .timeline import ruler

        p.fillRect(QRectF(0, 0, w, lanes.film), color("panel"))
        p.setFont(font(10 if lanes.ruler < 20 else 11))
        base = lanes.ruler
        for x, large, label in ruler(line.view, line.times):
            if not -80 < x < w + 4:
                continue
            p.setPen(QPen(color("control_line" if large else "line"), 1))
            p.drawLine(QPointF(x, base - (8 if large else 4)), QPointF(x, base))
            if label:
                p.setPen(color("text2"))
                p.drawText(QRectF(x + 4, 0, 120, base - 2), Qt.AlignmentFlag.AlignVCenter, label)
        p.setPen(QPen(color("line"), 1))
        p.drawLine(QPointF(0, base + 0.5), QPointF(w, base + 0.5))

    def _film(self, p: QPainter, s, line, lanes, w: float) -> None:
        high = lanes.film_high
        if high < 8:
            return
        top = lanes.film
        end = line.view.at(line.view.duration)
        p.fillRect(QRectF(0, top, w, high), color("viewport"))
        line._tiles = line.tiles()
        for a, b, frame in line._tiles:
            x, right = line.x(a), line.x(b)
            image = s.film.picture(frame) or (None if s.film.broken(frame) else s.film.nearest(frame))
            cell = QRectF(x, top, max(1.0, right - x), high)
            if image is None:
                if s.film.broken(frame):
                    p.fillRect(cell, QBrush(color("error", 0.35), Qt.BrushStyle.BDiagPattern))
                continue
            wide = high * image.width() / image.height()
            if wide <= cell.width():  # Closer than one picture for each cell: show it whole.
                p.drawImage(QRectF(x, top, wide, high), image)
            else:
                part = image.width() * cell.width() / wide
                p.drawImage(cell, image, QRectF((image.width() - part) / 2, 0, part, image.height()))
            p.setPen(QPen(color("viewport", 0.8), 1))
            p.drawLine(QPointF(x, top), QPointF(x, top + high))
        if end < w:
            p.fillRect(QRectF(end, lanes.film, w - end, lanes.bottom - lanes.film), color("back"))

    def _cover(self, p: QPainter, s, line, lanes, w: float) -> None:
        """All areas together. The states differ in height and pattern as well, not only in colour."""
        top, high = lanes.cover, lanes.cover_high
        for a, b, level in s.work.found.coverage:
            self._run(p, line, a, b, level, top, high, w)
        for a, b, level in s.work.marks():
            self._run(p, line, a, b, level, top, high, w)
        p.setPen(QPen(color("text2", 0.8), 1))
        for a, b in s.work.previews:  # Brackets around what has been previewed.
            x, right = line.x(a), line.x(b)
            if right > 0 and x < w:
                y = top + high + 1.5
                p.drawPolyline([QPointF(x + 0.5, y - 3), QPointF(x + 0.5, y), QPointF(right - 0.5, y),
                                QPointF(right - 0.5, y - 3)])

    def _wave(self, p: QPainter, s, line, lanes, w: float) -> None:
        """How loud it is, as an image with one column for each pixel of the screen."""
        if lanes.wave_high < 1:
            return
        top, high = lanes.wave, lanes.wave_high - 3
        end = min(w, line.view.at(line.view.duration))
        p.fillRect(QRectF(0, top, end, high), color("viewport", 0.6))
        wave = s.waves.wave
        if wave is None or end <= 0:
            return
        dpr = p.device().devicePixelRatioF() if p.device() else 1.0
        dpr = max(dpr, p.deviceTransform().m11())
        wide, tall = max(1, round(end * dpr)), max(4, round(high * dpr))
        bins, known = wave.columns(line.view.begin, line.view.density * dpr, wide)
        two = s.prefs.get("wave_stereo") and high >= 24
        if two:
            half = tall // 2
            image = np.vstack([_shape(bins[:, c], known, half, dpr) for c in (0, 1)])
            tall = 2 * half
        else:
            both = np.stack([bins[..., 0].min(1), bins[..., 1].max(1)], -1)
            image = _shape(both, known, tall, dpr)
        picture = QImage(image.data, wide, tall, 4 * wide, QImage.Format.Format_ARGB32_Premultiplied)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        p.drawImage(QRectF(0, top, wide / dpr, high), picture)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        if two:
            p.fillRect(QRectF(0, top + high / 2 - 0.5, end, 1), color("line"))

    @staticmethod
    def _run(p: QPainter, line, a: int, b: int, level: int, top: float, high: float, w: float) -> None:
        x, right = max(-4.0, line.x(a)), min(w + 4, line.x(b))
        if right <= -4 or x >= w + 4:
            return
        r = QRectF(x, top, max(1.0, right - x), high)
        if level == FULL:
            p.fillRect(r, color("done"))
        elif level == PART:
            p.fillRect(r.adjusted(0, high * 0.45, 0, 0), color("warn"))
        elif level == NOTHING:
            p.fillRect(r.adjusted(0, high - 2, 0, 0), color("control_line"))
        elif level == BUSY:
            p.fillRect(r, color("busy", 0.4))
            p.fillRect(r, QBrush(color("busy"), Qt.BrushStyle.BDiagPattern))
        elif level == FAILED:
            p.fillRect(r, color("error", 0.4))
            p.fillRect(r, QBrush(color("error"), Qt.BrushStyle.DiagCrossPattern))

    def _tracks(self, p: QPainter, s, line, lanes, w: float) -> None:
        doc, found = s.edit.document, s.work.found
        p.save()
        p.setClipRect(QRectF(0, lanes.tracks, w, max(0.0, lanes.bottom - lanes.tracks)))
        busy, waiting, failed = s.work.at_work_frames()
        render = s.work.render()
        for row, (n, layer) in enumerate(line.layers()):
            y = lanes.tracks + row * lanes.row - line.rows_up
            if y > lanes.bottom or y + lanes.row < lanes.tracks:
                continue
            chosen = n == doc.current
            if chosen:
                p.fillRect(QRectF(0, y, w, lanes.row), color("accent", 0.09))
            p.fillRect(QRectF(0, y + lanes.row - 1, w, 1), color("line", 0.55))
            x, right = line.x(layer.start), line.x(layer.stop)
            if right < 0 or x > w:
                continue
            tint, on = QColor(s.edit.tint(n)), layer.enabled
            bar = QRectF(max(-6.0, x), y + 2.5, max(3.0, min(w + 6, right) - max(-6.0, x)), lanes.row - 6)
            shape = QPainterPath()
            shape.addRoundedRect(bar, 3, 3)
            fill = QColor(tint)
            fill.setAlphaF((0.30 if chosen else 0.18) if on else 0.07)
            p.fillPath(shape, fill)
            p.save()
            p.setClipPath(shape, Qt.ClipOperation.IntersectClip)
            strip = 5.0
            state = found.areas.get(layer.id)
            foot = bar.bottom() - strip
            if on:
                p.fillRect(QRectF(bar.left(), foot, bar.width(), strip), color("viewport", 0.55))
            for a, b, level in found.by_area.get(layer.id, []) if state else []:
                if level == FULL:
                    p.fillRect(QRectF(line.x(a), foot, max(1.0, line.x(b) - line.x(a)), strip),
                               color("done", 1.0 if on else 0.4))
                elif level == PART:  # Lower as well, not only in another colour.
                    p.fillRect(QRectF(line.x(a), foot + strip / 2, max(1.0, line.x(b) - line.x(a)), strip / 2),
                               color("warn", 1.0 if on else 0.4))
            for spans, name, pattern in ((waiting.get(layer.id, []), "busy", Qt.BrushStyle.Dense6Pattern),
                                         (busy.get(layer.id, []), "busy", Qt.BrushStyle.BDiagPattern),
                                         (failed.get(layer.id, []), "error", Qt.BrushStyle.DiagCrossPattern)):
                for a, b in spans:
                    r = QRectF(line.x(a), bar.top(), max(1.0, line.x(b) - line.x(a)), bar.height())
                    p.fillRect(r, QBrush(color(name, 0.75), pattern))
            p.restore()
            p.setPen(QPen(tint if chosen else color(tint.name(), 0.55), 1.4 if chosen else 1,
                          Qt.PenStyle.SolidLine if on else Qt.PenStyle.DashLine))
            p.drawPath(shape)
            if chosen and not layer.locked and bar.width() > 24:  # Grips at the ends that can be pulled.
                for gx in (bar.left() + 3.5, bar.right() - 3.5):
                    p.setPen(QPen(color("text", 0.75), 1.4))
                    p.drawLine(QPointF(gx, bar.top() + 4), QPointF(gx, bar.bottom() - 4))
            making = render is not None and render[0] == layer.id
            words = [render[1] if making else layer.name]
            if layer.is_empty():
                words.append("nothing painted yet")
            if not on:
                words.append("off")
            if layer.locked:
                words.append("locked")
            room = QRectF(bar).adjusted(9, 0, -9, -3)
            room.setLeft(max(room.left(), 8.0))
            if room.width() > 24:
                p.setFont(font(11, QFont.Weight.Medium if chosen or making else QFont.Weight.Normal))
                p.setPen(color("text" if on else "text3"))
                text = p.fontMetrics().elidedText("  ·  ".join(words), Qt.TextElideMode.ElideRight, int(room.width()))
                p.drawText(room, Qt.AlignmentFlag.AlignVCenter, text)
        p.restore()

    def _cuts(self, p: QPainter, s, line, lanes, w: float) -> None:
        """Where a new shot begins: a notch in the film, without the flag and the colour of a marker."""
        if not s.prefs.get("scenes") or not s.cuts.cuts:
            return
        t = line.times[np.asarray(s.cuts.cuts)]
        x = (t[(t >= line.view.begin) & (t <= line.view.end())] - line.view.begin) * line.view.density
        if not len(x):
            return
        x = x[np.concatenate([[True], np.diff(np.floor(x / 3)) > 0])]  # Not several on top of each other.
        top, bottom = lanes.film, lanes.film + max(lanes.film_high, 8)
        thin = len(x) > w / 14  # Too many for shapes.
        p.setPen(QPen(color("back", 0.9), 3))
        p.drawLines([QLineF(v, top, v, bottom) for v in x])
        p.setPen(QPen(color("cut"), 1))
        p.drawLines([QLineF(v, top, v, bottom) for v in x])
        if thin:
            return
        notches = QPainterPath()
        for v in x:
            for y, way in ((top, 1), (bottom, -1)):
                notches.moveTo(v - 4, y)
                notches.lineTo(v + 4, y)
                notches.lineTo(v, y + 5 * way)
                notches.closeSubpath()
        p.fillPath(notches, color("cut"))

    def _part(self, p: QPainter, s, line, lanes, w: float) -> None:
        """The export range: brackets in the ruler, and what is not exported is darker."""
        if not s.part:
            return
        a, b = line.x(s.part[0]), line.x(s.part[1])
        end = line.view.at(line.view.duration)
        dark = color("back", 0.62)
        for left, right in ((0.0, min(a, w)), (max(0.0, b), min(w, end))):
            if right > left:
                p.fillRect(QRectF(left, lanes.film, right - left, lanes.tracks - 4 - lanes.film), dark)
        tint, high = color("range"), lanes.ruler
        left, right = max(-2.0, a), min(w + 2, b)
        if right > left:
            p.fillRect(QRectF(left, 0, right - left, 3), tint)
            p.fillRect(QRectF(left, 3, right - left, high - 3), color("range", 0.10))
        for x, way in ((a, -1), (b, 1)):
            if -12 < x < w + 12:
                p.fillRect(QRectF(x - 6 if way < 0 else x, 0, 6, high), tint)
                p.setPen(QPen(color("back"), 1))
                p.drawLine(QPointF(x + way * 3, 6), QPointF(x + way * 3, high - 5))
                p.setPen(QPen(tint, 1, Qt.PenStyle.DashLine))
                p.drawLine(QPointF(x, high), QPointF(x, lanes.tracks - 4))

    def _flags(self, p: QPainter, s, line, lanes, w: float, h: float) -> None:
        top, high = lanes.ruler + 1, lanes.flags - lanes.ruler - 1
        if s.loop:
            a, b = line.x(s.loop[0]), line.x(s.loop[1])
            on = s.prefs.get("loop") == "custom"
            r = QRectF(a, top + 2, max(2.0, b - a), high - 4)
            if r.right() > 0 and r.left() < w:
                p.fillRect(r, color("accent", 0.35 if on else 0.14))
                p.setPen(QPen(color("accent", 1.0 if on else 0.5), 1.5))
                for x in (a, b):
                    p.drawLine(QPointF(x, top + 1), QPointF(x, top + high - 1))
                    p.setPen(QPen(color("accent", 0.35 if on else 0.15), 1))
                    p.drawLine(QPointF(x, lanes.film), QPointF(x, lanes.tracks - 4))
                    p.setPen(QPen(color("accent", 1.0 if on else 0.5), 1.5))
        markers = s.edit.document.markers
        p.setFont(font(10))
        for k, m in enumerate(markers):
            x = line.x(m.frame)
            if not -120 < x < w + 6:
                continue
            tint = QColor(line.color_of(m))
            thin = QColor(tint)
            thin.setAlphaF(0.55)
            p.setPen(QPen(thin, 1))
            p.drawLine(QPointF(x, top + high - 2), QPointF(x, lanes.tracks - 4))
            flag = QPainterPath(QPointF(x, top + 1))
            for dx, dy in ((7, 0), (7, high - 6), (0, high - 2)):
                flag.lineTo(x + dx, top + 1 + dy)
            flag.closeSubpath()
            p.fillPath(flag, tint)
            after = line.x(markers[k + 1].frame) if k + 1 < len(markers) else 1e9
            text = line.title_of(m)
            if after - x > p.fontMetrics().horizontalAdvance(text) + 18:
                p.setPen(color("text2"))
                p.drawText(QRectF(x + 11, top, 200, high), Qt.AlignmentFlag.AlignVCenter, text)
        if line.caught is not None:
            x = line.x(line.caught)
            p.setPen(QPen(color("warn"), 1))
            p.drawLine(QPointF(x, 0), QPointF(x, h))


class Overview(QQuickPaintedItem):
    """The whole video in a few points of height: what is finished, the export range, the loop and the markers. It is
    only painted again if one of them changes, not while the timeline moves."""

    given = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.studio = None
        self.painted = 0
        self._seen = None
        self.setOpaquePainting(True)

    def _set(self, studio) -> None:
        if studio is not None and studio is not self.studio:
            self.studio = studio
            studio.line.canvas_changed.connect(self._look)
            studio.line.markersChanged.connect(self._look)
            self.given.emit()

    source = Property(QObject, lambda s: s.studio, _set, notify=given)

    def _look(self) -> None:
        s = self.studio
        if s.info is None or not self.isVisible():
            self._seen = None
            return
        now = (id(s.work.found.overall), s.part, s.loop, s.edit.document.markers, tuple(s.work.marks()),
               s.prefs.get("scenes") and len(s.cuts.cuts))
        if now != self._seen:
            self._seen = now
            self.update()

    def paint(self, p: QPainter) -> None:
        s, w, h = self.studio, self.width(), self.height()
        p.fillRect(QRectF(0, 0, w, h), color("viewport"))
        if s is None or s.info is None:
            return
        self.painted += 1
        line = s.line
        scale = w / max(1e-6, line.view.duration)

        def x(frame: int) -> float:
            return float(line.times[min(frame, line.frames())]) * scale

        if s.prefs.get("scenes") and 0 < len(s.cuts.cuts) < w / 5:
            p.setPen(QPen(color("cut", 0.45), 1))
            p.drawLines([QLineF(x(c), h * 0.3, x(c), h - 5) for c in s.cuts.cuts])
        for a, b, level in [*s.work.found.coverage, *s.work.marks()]:
            tint, high = {FULL: ("done", 4), PART: ("warn", 2.5), NOTHING: ("control_line", 1.5), BUSY: ("busy", 4),
                          FAILED: ("error", 4)}[level]
            p.fillRect(QRectF(x(a), h - high - 1, max(1.0, x(b) - x(a)), high), color(tint))
        for span, tint, y in ((s.loop, "accent", 3.5), (s.part, "range", 0.0)):
            if span:
                left, wide = x(span[0]), max(2.0, x(span[1]) - x(span[0]))
                if tint == "range":
                    p.fillRect(QRectF(left, 0, wide, h), color(tint, 0.13))
                p.fillRect(QRectF(left, y, wide, 2.5), color(tint))
        for m in s.edit.document.markers:
            p.fillRect(QRectF(x(m.frame) - 1, 2, 2, h * 0.55), QColor(line.color_of(m)))


def _shape(bins: np.ndarray, known: np.ndarray, tall: int, dpr: float) -> np.ndarray:
    """Colours for ``tall`` rows. Quiet sound is drawn a little louder than it is, or speech would hardly show."""
    size = np.abs(bins / 127.0) ** 0.7 * (tall / 2 - 1)
    up, down = size[:, 1], size[:, 0]
    least = 0.5 * dpr  # Silence is a thin line.
    middle = tall / 2
    rows = np.arange(tall, dtype=np.float32)[:, None]
    cover = np.minimum(rows + 1, middle + np.maximum(down, least)) - np.maximum(rows, middle - np.maximum(up, least))
    cover = cover.clip(0, 1)
    if not known.all():  # Not known yet is not the same as silent.
        dots = (np.arange(len(known)) // max(1, round(3 * dpr)) % 2 == 0) * 0.5
        cover = np.where(known, cover, (np.abs(rows + 0.5 - middle) < dpr / 2 + 0.01) * dots)
    c = color("wave")
    out = np.empty((tall, len(known), 4), np.uint8)
    for k, v in enumerate((c.blue(), c.green(), c.red(), 255)):
        out[..., k] = cover * v
    return out


class Still(QQuickPaintedItem):
    """The small picture of one frame, or the closest there is until it has been made."""

    changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.studio, self._frame = None, -1
        self.exact = False

    def _set(self, studio) -> None:
        if studio is not None and studio is not self.studio:
            self.studio = studio
            studio.film.made.connect(self.update)
            self.changed.emit()

    def _set_frame(self, frame: int) -> None:
        if frame != self._frame:
            self._frame = frame
            self.changed.emit()
            self.update()

    def paint(self, p: QPainter) -> None:
        s = self.studio
        if s is None or s.info is None or self._frame < 0:
            return
        image: QImage | None = s.film.picture(self._frame)
        self.exact = image is not None
        image = image or s.film.nearest(self._frame)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        whole = QRectF(0, 0, self.width(), self.height())
        p.fillRect(whole, color("viewport"))
        if image is None:
            return
        scale = min(whole.width() / image.width(), whole.height() / image.height())
        w, h = image.width() * scale, image.height() * scale
        p.drawImage(QRectF((whole.width() - w) / 2, (whole.height() - h) / 2, w, h), image)
        if not self.exact:
            p.fillRect(whole, color("viewport", 0.35))
            p.setPen(color("text2"))
            p.setFont(font(11))
            p.drawText(whole.adjusted(0, 0, -6, -4), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom, "…")

    source = Property(QObject, lambda s: s.studio, _set, notify=changed)
    frame = Property(int, lambda s: s._frame, _set_frame, notify=changed)


__all__ = ["BUSY", "FAILED", "Canvas", "Still", "full_clock"]
