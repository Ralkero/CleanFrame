"""What the mouse does on the picture. QML passes every movement on, so all of it can be tested without a window."""

from __future__ import annotations

from PySide6.QtCore import Property, QObject, QPointF, QRectF, Qt, Signal, Slot

from ..masks import draw

SELECT, HAND, BRUSH, ERASER, RECT, POLYGON, LASSO, PROTECT, LENS = (
    "select", "hand", "brush", "eraser", "rect", "polygon", "lasso", "protect", "lens")
# Name, title, key, icon, what it does.
TOOLS = (
    (SELECT, "Select", "A", "mouse-pointer-2", "Click a painted area in the picture to select it"),
    (HAND, "Move picture", "H", "hand", "Drag to move the picture"),
    (BRUSH, "Brush", "B", "brush", "Paint over what should disappear"),
    (ERASER, "Eraser", "E", "eraser", "Take paint away"),
    (RECT, "Rectangle", "R", "square-dashed", "Drag a rectangle"),
    (POLYGON, "Polygon", "G", "pentagon", "Click the corners. Click the first one to finish"),
    (LASSO, "Lasso", "S", "lasso", "Draw around what should disappear"),
    (PROTECT, "Protection brush", "K", "shield", "Paint over what must stay exactly as it is"),
    (LENS, "Magnifier", "Z", "zoom-in", "Look closely, without painting"),
)
ROUND = (BRUSH, ERASER, PROTECT)
OUTLINES = (RECT, POLYGON, LASSO)
LEAST, MOST = 1, 600


class Tools(QObject):
    changed = Signal()  # The tool or how it is set.
    moved = Signal()  # The cursor or an outline that is being drawn.

    def __init__(self, studio) -> None:
        super().__init__()
        self.s, self.view = studio, studio.view
        self._tool, self._size, self._target = BRUSH, 40, "remove"
        self.points: list[tuple[float, float]] = []  # An outline in video pixels.
        self.doing = ""  # "", paint, outline, pan, split
        self._at = QPointF()  # On the item, for moving.
        self._last: tuple[float, float] | None = None  # In video pixels: where the stroke is.
        self._before: tuple[float, float] | None = None  # Where the stroke before ended, for straight lines.
        self._erase = False
        self._modifiers = Qt.KeyboardModifier.NoModifier

    # -- choosing
    def _set_tool(self, tool: str) -> None:
        if tool != self._tool and tool in [t[0] for t in TOOLS]:
            self.stop()
            self._tool = tool
            self.view.take_lens(tool == LENS)
            self.changed.emit()
            self.moved.emit()

    def _set_size(self, size: float) -> None:
        size = min(MOST, max(LEAST, round(size)))
        if size != self._size:
            self._size = size
            self.changed.emit()
            self.moved.emit()

    @Slot(int)
    def grow(self, steps: int) -> None:
        """One step is about 15 percent, but always at least one pixel."""
        size = self._size
        for _ in range(abs(steps)):
            size = max(size + 1, round(size * 1.15)) if steps > 0 else min(size - 1, round(size / 1.15))
        self._set_size(size)

    def _set_target(self, target: str) -> None:
        if target != self._target:
            self._target = target
            self.changed.emit()

    def protects(self) -> bool:
        return self._tool == PROTECT or (self._target == "protect" and self._tool in (*OUTLINES, BRUSH, ERASER))

    def erases(self) -> bool:
        """Ctrl or Alt turn a tool around for as long as they are held."""
        turned = bool(self._modifiers & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier))
        return (self._tool == ERASER) != turned

    # -- the mouse. Positions are points on the item.
    @Slot(float, float, int, int)
    def press(self, x: float, y: float, button: int, modifiers: int) -> None:
        self._modifiers, self._at = Qt.KeyboardModifier(modifiers), QPointF(x, y)
        self.view.point(x, y)
        if self.s.info is None:
            return
        if button == Qt.MouseButton.MiddleButton.value or self._tool in (HAND, LENS):
            self.doing = "pan"
            return self.moved.emit()
        if button == Qt.MouseButton.RightButton.value:
            return self.close_outline() if self.points else None
        if self._near_split(x, y):
            self.doing = "split"
            return self.moved.emit()
        at = self.view.video_at(x, y)
        if self._tool == SELECT:
            return self._pick(at)
        if self._tool == POLYGON and self.points:
            return self._corner(x, y, at)
        if not self._may_edit():
            return None
        self._erase = self.erases()
        if self._tool in ROUND:
            self.s.edit.document.checkpoint()
            self.s.edit.stroking, self.doing = True, "paint"
            self.s.edit.follow()  # On a finished area the paint is hidden until now.
            shift = self._modifiers & Qt.KeyboardModifier.ShiftModifier
            self._stroke([self._before, at] if shift and self._before else [at])
        else:
            self.doing, self.points = "outline", [at]
        return self.moved.emit()

    @Slot(float, float, int)
    def move(self, x: float, y: float, modifiers: int) -> None:
        self._modifiers = Qt.KeyboardModifier(modifiers)
        before, self._at = self._at, QPointF(x, y)
        self.view.point(x, y)
        if self.doing == "pan":
            self.view.pan(x - before.x(), y - before.y())
        elif self.doing == "split":
            self.view.setProperty("split", y / self.view.h if self.view.mode == "stack" else x / self.view.w)
        elif self.doing == "paint":
            self._stroke([self._last, self.view.video_at(x, y)])
        elif self.doing == "outline" and self._tool == LASSO:
            at = self.view.video_at(x, y)
            if abs(at[0] - self.points[-1][0]) + abs(at[1] - self.points[-1][1]) >= 1 / max(1.0, self.view.zoom):
                self.points.append(at)
        self.moved.emit()

    @Slot(float, float)
    def release(self, x: float, y: float) -> None:
        doing, self.doing = self.doing, "outline" if self.doing == "outline" and self._tool == POLYGON else ""
        if doing == "paint":
            self.s.edit.stroking = False
            self._before = self._last
            self.s.edit.edited(paint=False)
            self.s.edit._count.start()
        elif doing == "outline" and self._tool == RECT:
            a, b = self.points[0], self.view.video_at(x, y)
            self.points = []
            if abs(a[0] - b[0]) >= 0.5 and abs(a[1] - b[1]) >= 0.5:
                corners = min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])
                x0, y0, x1, y1 = (round(v) for v in corners)  # Whole pixels, as the outline showed.
                self._fill(lambda doc, **how: doc.rectangle(x0, y0, max(x0 + 1, x1), max(y0 + 1, y1), **how))
        elif doing == "outline" and self._tool == LASSO:
            self.close_outline()
        self.moved.emit()

    @Slot()
    def leave(self) -> None:
        if not self.doing or self.doing == "outline":
            self.view.point(None)
            self.moved.emit()

    @Slot(float, float, float, int)
    def wheel(self, x: float, y: float, steps: float, modifiers: int) -> None:
        if modifiers & Qt.KeyboardModifier.ShiftModifier.value and self._tool in ROUND:
            self.grow(max(1, round(steps)) if steps > 0 else min(-1, round(steps)))
        else:
            self.view.zoomBy(1.2 ** steps, x, y)
            self.moved.emit()

    @Slot(int)
    def modifiers(self, now: int) -> None:
        self._modifiers = Qt.KeyboardModifier(now)
        self.moved.emit()

    @Slot(result=bool)
    def stop(self) -> bool:
        """Give up an outline. Returns whether there was one."""
        had, self.points = bool(self.points), []
        if self.doing == "outline":
            self.doing = ""
        self.moved.emit()
        return had

    @Slot()
    def close_outline(self) -> None:
        points, self.points, self.doing = self.points, [], ""
        if len(points) >= 3:
            self._fill(lambda doc, **how: doc.polygon(points, **how))
        self.moved.emit()

    # -- doing it
    def _may_edit(self) -> bool:
        doc = self.s.edit.document
        if doc is None or self.s.edit.locked():
            return False
        layer = doc.layer
        if not layer.enabled:
            self.s.say(f"“{layer.name}” is switched off, so its paint has no effect.", action="area.on",
                       button="Switch on")
        elif not layer.start <= self.s.play.position < layer.stop:
            self.s.say(f"“{layer.name}” is not active at this frame. The paint counts where it is.",
                       action="area.goto", button="Go there")
        if not layer.visible:
            layer.visible = True  # Painting something invisible would look broken.
        return True

    def _stroke(self, points: list) -> None:
        edit = self.s.edit
        self._last = points[-1]
        edit.remark(edit.document.stroke(points, self._size, erase=self._erase, protect=self.protects()))

    def _fill(self, how) -> None:
        edit = self.s.edit
        edit.document.checkpoint()
        edit.remark(how(edit.document, erase=self._erase, protect=self.protects()))
        edit.edited(paint=False)

    def _corner(self, x: float, y: float, at: tuple[float, float]) -> None:
        first = self.view.item_at(*self.points[0], near=x)
        if len(self.points) >= 3 and abs(first.x() - x) + abs(first.y() - y) < 12:
            return self.close_outline()
        self.points.append(at)
        return self.moved.emit()

    def _pick(self, at: tuple[float, float]) -> None:
        """The area under the pointer; clicking again takes the next one below."""
        doc = self.s.edit.document
        x, y = int(at[0] // 1), int(at[1] // 1)
        if not (0 <= x < doc.width and 0 <= y < doc.height):
            return
        reach = max(1, round(5 / self.view.zoom))
        part = slice(max(0, y - reach), y + reach + 1), slice(max(0, x - reach), x + reach + 1)
        hit = [n for n, layer in enumerate(doc.layers) if layer.visible and layer.bitmap[part].any()]
        if hit:
            self.s.edit.select(hit[(hit.index(doc.current) + 1) % len(hit)] if doc.current in hit else hit[-1])
        else:
            self.s.say("There is no paint here.")

    def _near_split(self, x: float, y: float) -> bool:
        view = self.view
        return (view.mode == "split" and abs(x - view._split * view.w) < 9) or \
            (view.mode == "stack" and abs(y - view._split * view.h) < 9)

    # -- what the window draws
    def ring(self) -> QRectF:
        """Where the brush would paint right now, exactly."""
        p = self.view.pointer
        if p is None or self._tool not in ROUND or self.s.info is None or self.doing in ("pan", "split"):
            return QRectF()
        size = draw.brush_size(self._size)
        return self.view.brush_box(draw.spot(self.view.video_at(p.x(), p.y()), size), size, p.x())

    def outline(self) -> list[QPointF]:
        """The shape being drawn, on the item."""
        p = self.view.pointer
        if not self.points or self.s.info is None:
            return []
        near = p.x() if p else 0.0
        if self._tool == RECT and p is not None:
            (ax, ay), (bx, by) = self.points[0], self.view.video_at(p.x(), p.y())
            corners = [(round(a), round(b)) for a, b in ((ax, ay), (bx, ay), (bx, by), (ax, by), (ax, ay))]
            return [self.view.item_at(*c, near=near) for c in corners]
        out = [self.view.item_at(*c, near=near) for c in self.points]
        if self._tool == POLYGON and p is not None:
            out.append(QPointF(p))
        return out

    def cursor(self) -> str:
        p = self.view.pointer
        if self.s.info is None:
            return "arrow"
        if self.doing == "pan":
            return "closed hand"
        if self._tool in (HAND, LENS):
            return "open hand"
        if self.doing == "split" or (p is not None and self._near_split(p.x(), p.y())):
            return "vertical" if self.view.mode == "stack" else "horizontal"
        return "none" if self._tool in ROUND else "arrow" if self._tool == SELECT else "cross"

    def hint(self) -> str:
        extra = {BRUSH: "Ctrl erases, Shift draws straight lines, [ and ] change the size",
                 ERASER: "Ctrl paints, [ and ] change the size", PROTECT: "Ctrl takes protection away",
                 RECT: "Ctrl erases", LASSO: "Ctrl erases", POLYGON: "Right-click also finishes, Esc gives up",
                 LENS: "Drag moves the picture"}
        about = next(t[4] for t in TOOLS if t[0] == self._tool)
        return f"{about}.  {extra[self._tool]}." if self._tool in extra else f"{about}."

    def where(self) -> str:
        """The pixel of the video under the pointer, counted from 0."""
        p = self.view.pointer
        if p is None or self.s.info is None:
            return ""
        x, y = self.view.video_at(p.x(), p.y())
        return f"x {int(x // 1)}, y {int(y // 1)}"

    tool = Property(str, lambda s: s._tool, _set_tool, notify=changed)
    size = Property(int, lambda s: s._size, _set_size, notify=changed)
    target = Property(str, lambda s: s._target, _set_target, notify=changed)
    isRound = Property(bool, lambda s: s._tool in ROUND, notify=changed)  # noqa: N815
    isShape = Property(bool, lambda s: s._tool in OUTLINES, notify=changed)  # noqa: N815
    about = Property(str, hint, notify=changed)
    ringBox = Property(QRectF, ring, notify=moved)  # noqa: N815
    ringKind = Property(str, lambda s: ("shield" if s.protects() else "paint") + (" off" if s.erases() else ""),  # noqa: N815
                        notify=moved)
    line = Property("QVariantList", outline, notify=moved)
    pointer = Property(str, cursor, notify=moved)
    spot = Property(str, where, notify=moved)
    active = Property(str, lambda s: s.doing, notify=moved)
