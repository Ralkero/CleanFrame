"""Starting the new window, and what happens if it cannot start."""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, QUrl
from PySide6.QtGui import QFontDatabase, QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterType
from PySide6.QtQuick import QSGRendererInterface

from .theme import ASSETS, C

log = logging.getLogger(__name__)
UI = Path(__file__).with_name("ui")
PATIENCE = 20000  # Milliseconds until a window that never drew anything counts as failed.


def prepare() -> None:
    """Settings that Qt reads once. Call this before there is an application object."""
    # Draw on the window's own thread. With a thread for drawing, Python and Qt can wait for each other for ever, and
    # it is not faster: docs/ui/FRONTEND_EVALUATION.md.
    os.environ.setdefault("QSG_RENDER_LOOP", "basic")
    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")


def colours() -> dict[str, str]:
    """The classic theme's colours and what takes their place, so that shared dialogs look like this window."""
    from ..ui import theme

    return {theme.BACK: C["back"], theme.PANEL: C["panel"], theme.RAISED: C["raised"], theme.LINE: C["control_line"],
            theme.TEXT: C["text"], theme.MUTED: C["text2"], theme.ACCENT: C["accent"],
            theme.ACCENT_HOVER: C["accent_hover"], theme.GOOD: C["done"], theme.WARN: C["warn"],
            "border-radius: 6px": "border-radius: 4px", "font-size: 13px": "font-size: 12px"}


class Failed(Exception):
    """The window cannot be shown. The text is technical."""


class Keys(QObject):
    """Keys that do something for as long as they are held, which QML's shortcuts cannot do."""

    def __init__(self, studio, window) -> None:
        super().__init__(window)
        self.s, self.window = studio, window
        self.held: set[int] = set()

    def eventFilter(self, _object, event) -> bool:  # noqa: N802
        kind = event.type()
        if kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            key, down = event.key(), kind == QEvent.Type.KeyPress
            if key in (Qt.Key.Key_Control, Qt.Key.Key_Alt, Qt.Key.Key_Shift):
                self.s.tools.modifiers(event.modifiers().value)
            if key in (Qt.Key.Key_Q, Qt.Key.Key_X) and self.s.info:
                if down and (event.modifiers() or self._typing()):
                    return False
                if not event.isAutoRepeat():
                    self._hold(key, down)
                return down or key in self.held
        elif kind in (QEvent.Type.FocusOut, QEvent.Type.WindowDeactivate):
            for key in list(self.held):
                self._hold(key, False)
        return False

    def _typing(self) -> bool:
        item = self.window.activeFocusItem()
        return bool(item and item.inherits("QQuickTextInput") or item and item.inherits("QQuickTextEdit"))

    def _hold(self, key: int, down: bool) -> None:
        if down == (key in self.held):
            return
        (self.held.add if down else self.held.discard)(key)
        if key == Qt.Key.Key_Q:
            self.s.view.hold(down)
        else:
            if down:
                self._lens = self.s.view._lens
            self.s.view.set_lens(True if down else self._lens)


class Shell:
    """The window and the objects behind it."""

    def __init__(self, ai: bool = True) -> None:
        from .batch import Sample
        from .canvas import Canvas, Overview, Still
        from .studio import Studio
        from .video import VideoItem

        for font in ASSETS.glob("*.ttf"):
            if QFontDatabase.addApplicationFont(str(font)) < 0:
                raise Failed(f"{font.name} could not be loaded")
        for kind, name in ((VideoItem, "VideoItem"), (Canvas, "TimeCanvas"),
                           (Overview, "OverviewCanvas"), (Still, "StillPicture"),
                           (Sample, "SamplePicture")):
            qmlRegisterType(kind, "CleanFrame", 1, 0, name)
        self.studio = Studio(ai)
        self.engine = QQmlApplicationEngine()
        self.warnings: list[str] = []
        self.engine.warnings.connect(self._warned)
        self.engine.rootContext().setContextProperty("studio", self.studio)
        self.engine.load(QUrl.fromLocalFile(str(UI / "Main.qml")))
        if not self.engine.rootObjects():
            self.studio.close()
            raise Failed("\n".join(self.warnings) or "The window's description could not be loaded")
        self.window = self.engine.rootObjects()[0]
        self.studio.dialogs.window = self.window
        self.studio.attention.watch(self.window)
        self.window.screenChanged.connect(self._screen)
        self._screen()
        self.keys = Keys(self.studio, self.window)
        self.window.installEventFilter(self.keys)

    def _screen(self, *_screen) -> None:
        """A finished picture waits for the desktop to put it together, which takes one refresh of the screen."""
        screen = self.window.screen()
        self.studio.player.screen = 1 / max(30.0, screen.refreshRate()) if screen else 0.0

    def _warned(self, warnings) -> None:
        for w in warnings:
            self.warnings.append(w.toString())
            log.warning("QML: %s", w.toString())

    def close(self) -> None:
        """Take the window down before Python takes the objects away that it still looks at."""
        self.studio.close()
        self.window.removeEventFilter(self.keys)
        self.window.close()
        self.engine.deleteLater()
        QGuiApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


def start(file: str, drawn: Callable[[], None], failed: Callable[[str], None]) -> Shell:
    """Show the window. ``drawn`` is called once its first picture is on screen, ``failed`` if that never happens."""
    shell = Shell()
    window, state = shell.window, {"done": False}

    def first() -> None:
        if not state["done"]:
            state["done"] = True
            watch.stop()
            # Without a graphics driver Qt draws the panels with the processor and leaves the video out.
            if window.rendererInterface().graphicsApi() == QSGRendererInterface.GraphicsApi.Software and \
                    QGuiApplication.platformName() != "offscreen":
                QTimer.singleShot(0, lambda: failed("Qt found no graphics driver and draws in software."))
            else:
                QTimer.singleShot(0, drawn)

    def bad(text: str) -> None:
        if not state["done"]:
            state["done"] = True
            watch.stop()
            QTimer.singleShot(0, lambda: failed(text))

    watch = QTimer(window, singleShot=True, interval=PATIENCE)
    watch.timeout.connect(lambda: bad("Nothing was drawn within 20 seconds.") if window.isExposed() else watch.start())
    window.sceneGraphError.connect(lambda _kind, text: bad(text))
    window.frameSwapped.connect(first, Qt.ConnectionType.DirectConnection)
    watch.start()
    window.show()
    shell.studio.started(file)
    return shell
