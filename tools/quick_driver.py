"""Uses the new window like a person would: real clicks, keys and wheel turns, and pictures of the result.

For tests, measurements and screenshots. Call ``isolated.enter()`` before importing this, and run it on a desktop nobody
sees with ``tools/hidden_desktop.py``.
"""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Callable
from pathlib import Path

if not os.environ.get("CLEANFRAME_KEEP_OUT"):
    raise SystemExit("Call isolated.enter() first, so that nothing touches real settings and results")
os.environ.setdefault("QT_D3D_NO_VBLANK_THREAD", "1")  # A desktop that nobody sees has no screen refresh to wait for.

from cleanframe.quick.app import Shell, colours, prepare  # noqa: E402

prepare()

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QFocusEvent, QGuiApplication, QKeyEvent, QKeySequence, QMouseEvent, QWheelEvent  # noqa: E402
from PySide6.QtQuick import QQuickItem, QSGRendererInterface  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

NONE, LEFT = Qt.KeyboardModifier.NoModifier, Qt.MouseButton.LeftButton


class Driver:
    def __init__(self, size: tuple[int, int] = (1440, 900), ai: bool = True) -> None:
        from cleanframe.ui import theme

        self.app = QApplication.instance() or QApplication(sys.argv[:1])
        theme.apply(self.app, colours())
        self.shell = Shell(ai)
        self.window, self.s = self.shell.window, self.shell.studio
        self.window.resize(*size)
        self.window.show()
        self.window.requestActivate()
        self.buttons = Qt.MouseButton.NoButton
        self.spin(0.3)
        if not self.window.isActive():  # Not every desktop gives windows the keyboard.
            self.app.sendEvent(self.window, QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.ActiveWindowFocusReason))
        if self.window.rendererInterface().graphicsApi() == QSGRendererInterface.GraphicsApi.Software:
            # Without a screen the video is left out, so nobody reports that a picture was drawn.
            self.reported = -1
            self.screen = QTimer(interval=8, timeout=self._draw)
            self.screen.start()

    def _draw(self) -> None:
        """As the real one: once for each picture that is drawn, not for those it never got to see."""
        shown = self.s.shown
        if shown is not None and shown.serial != self.reported and self.window.isVisible():
            self.reported = shown.serial
            self.s.picture_drawn()

    # -- waiting
    def spin(self, seconds: float = 0.0) -> None:
        end = time.perf_counter() + seconds
        while True:
            self.app.processEvents()
            QGuiApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
            if time.perf_counter() >= end:
                return
            time.sleep(0.002)

    def until(self, what: Callable[[], bool], seconds: float = 30.0, name: str = "") -> None:
        end = time.perf_counter() + seconds
        while not what():
            if time.perf_counter() > end:
                raise TimeoutError(name or f"This did not happen within {seconds:.0f} s")
            self.app.processEvents()
            time.sleep(0.001)

    def open(self, path: str | Path) -> None:
        self.s.open(str(path))
        self.until(lambda: self.s.info is not None and self.s._loader is None and self.s.shown is not None, 60, "open")
        self.settle()

    def settle(self) -> None:
        self.until(lambda: not self.s.work.results.busy and not self.s.work._soon.isActive(), 60, "results")
        self.spin(0.15)

    def film(self) -> None:
        self.spin(0.1)
        self.until(lambda: not self.s.film.busy(), 60, "film")
        self.spin(0.1)

    # -- finding
    def items(self, root: QQuickItem | None = None):
        todo = [root or self.window.contentItem()]
        while todo:
            item = todo.pop(0)
            if item.isVisible():
                yield item
                todo += item.childItems()

    def find(self, name: str) -> QQuickItem:
        found = [i for i in self.items() if i.objectName() == name]
        if not found:
            raise LookupError(f"Nothing visible is called {name!r}")
        return found[-1]

    def there(self, name: str) -> bool:
        return any(i.objectName() == name for i in self.items())

    def place(self, item: QQuickItem | str, x: float | None = None, y: float | None = None) -> QPointF:
        item = self.find(item) if isinstance(item, str) else item
        return item.mapToScene(QPointF(item.width() / 2 if x is None else x, item.height() / 2 if y is None else y))

    # -- the mouse
    def _mouse(self, kind, p: QPointF, button, modifiers) -> None:
        everywhere = QPointF(self.window.mapToGlobal(p.toPoint()))
        self.app.sendEvent(self.window, QMouseEvent(kind, p, everywhere, button, self.buttons, modifiers))

    def move(self, p: QPointF, modifiers=NONE) -> None:
        self._mouse(QEvent.Type.MouseMove, p, Qt.MouseButton.NoButton, modifiers)

    def down(self, p: QPointF, button=LEFT, modifiers=NONE) -> None:
        self.move(p, modifiers)
        self.buttons = button
        self._mouse(QEvent.Type.MouseButtonPress, p, button, modifiers)

    def up(self, p: QPointF, button=LEFT, modifiers=NONE) -> None:
        self.buttons = Qt.MouseButton.NoButton
        self._mouse(QEvent.Type.MouseButtonRelease, p, button, modifiers)

    def click(self, what, x=None, y=None, button=LEFT, modifiers=NONE) -> None:
        p = what if isinstance(what, QPointF) else self.place(what, x, y)
        self.down(p, button, modifiers)
        self.up(p, button, modifiers)
        self.spin(0.05)

    def drag(self, points: list[QPointF], button=LEFT, modifiers=NONE, steps: int = 8) -> None:
        self.down(points[0], button, modifiers)
        for a, b in zip(points, points[1:], strict=False):
            for n in range(1, steps + 1):
                self.move(a + (b - a) * (n / steps), modifiers)
                self.app.processEvents()
        self.up(points[-1], button, modifiers)
        self.spin(0.05)

    def wheel(self, p: QPointF, steps: float, modifiers=NONE) -> None:
        everywhere = QPointF(self.window.mapToGlobal(p.toPoint()))
        self.app.sendEvent(self.window, QWheelEvent(p, everywhere, QPoint(), QPoint(0, round(120 * steps)),
                                                    self.buttons, modifiers, Qt.ScrollPhase.NoScrollPhase, False))

    def at(self, x: float, y: float) -> QPointF:
        """Where a pixel of the video is in the window."""
        return self.find("picture").mapToScene(self.s.view.item_at(x, y))

    # -- the keyboard
    def key(self, keys: str, release: bool = True) -> None:
        from PySide6.QtTest import QTest

        combination = QKeySequence(keys)[0]
        QTest.keyPress(self.window, combination.key(), combination.keyboardModifiers())
        if release:
            QTest.keyRelease(self.window, combination.key(), combination.keyboardModifiers())
        self.spin(0.05)

    def let_go(self, keys: str) -> None:
        from PySide6.QtTest import QTest

        QTest.keyRelease(self.window, QKeySequence(keys)[0].key())
        self.spin(0.05)

    def type(self, text: str) -> None:
        """Into the field that has the keyboard."""
        for letter in text:
            for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
                self.app.sendEvent(self.window, QKeyEvent(kind, ord(letter.upper()), NONE, letter))
        self.spin(0.05)

    # -- the end
    def shot(self, path: str | Path) -> None:
        self.spin(0.25)
        image = self.window.grabWindow()
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        assert image.save(str(path)), path

    screen = None

    def close(self) -> None:
        if self.screen:
            self.screen.stop()
        self.s._dirty = False
        self.shell.close()
        self.spin(0.1)
