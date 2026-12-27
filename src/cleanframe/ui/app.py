"""Starting the desktop app."""

from __future__ import annotations

import ctypes
import logging
import sys
import traceback
from logging.handlers import RotatingFileHandler

from .. import __version__, about, paths

FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
APP_ID = "Ralkero.CleanFrame"  # Also set on the shortcuts by the installer, so that Windows groups them together.
MUTEX = "CleanFrameIsRunning"  # The installer waits until no copy holds it.
log = logging.getLogger("cleanframe")


def _message(text: str) -> None:
    """Without Qt, which may be what is broken."""
    if sys.platform == "win32":
        ctypes.windll.user32.MessageBoxW(None, text, "CleanFrame", 0x10)
    else:
        print(text, file=sys.stderr)


def run(argv: list[str]) -> int:
    try:
        return _run(argv)
    except Exception:
        log.exception("CleanFrame could not start")
        try:
            place = f"The log is in\n{paths.logs_dir()}"
        except OSError:
            place = "Its data folder could not be opened either."
        _message(f"CleanFrame could not start.\n\n{traceback.format_exc(limit=-1).strip()[-600:]}\n\n{place}")
        return 1


def _run(argv: list[str]) -> int:
    handler = RotatingFileHandler(paths.logs_dir() / "app.log", maxBytes=1 << 20, backupCount=2, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[handler], format=FORMAT)
    sys.excepthook = lambda *exc: log.error("Unhandled error", exc_info=exc)
    log.info("CleanFrame %s starting, %s", __version__, "packaged" if paths.frozen() else "from source")
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID + (".Preview" if about.preview() else ""))
        if about.kind() == "installed":
            ctypes.windll.kernel32.CreateMutexW(None, False, MUTEX)  # Released when the process ends.

    chosen, file = _choice(argv)
    if chosen == "new":  # Qt reads this once, when the application object is made.
        from ..quick.app import prepare

        prepare()

    from PySide6.QtWidgets import QApplication

    from ..desk.tidy import Tidy
    from . import theme

    app = QApplication(sys.argv[:1])
    app.setApplicationName("CleanFrame")
    app.setApplicationVersion(__version__)
    app.setWindowIcon(theme.app_icon())
    app.tidy = Tidy(app)  # Kept, because Qt may be gone before an object that nothing refers to.
    return Launcher(app, chosen == "new", "--new" in argv, file).run()


def _settings():
    from PySide6.QtCore import QSettings

    return QSettings(str(paths.home() / "settings.ini"), QSettings.Format.IniFormat)


def _choice(argv: list[str]) -> tuple[str, str]:
    """Which window, and the file to open. ``--new`` and ``--legacy`` go before what the user chose in the app. Who
    never chose gets the new one."""
    files = [a for a in argv if a not in ("--new", "--legacy")]
    chosen = "new" if "--new" in argv else "classic" if "--legacy" in argv else \
        _settings().value("interface", "")
    return "classic" if chosen == "classic" else "new", files[0] if files else ""


class Launcher:
    """Opens the new or the classic window. If the new one cannot start, the classic one opens instead: once, and only
    in this direction, so the two can never keep starting each other."""

    def __init__(self, app, new: bool, asked: bool, file: str) -> None:
        self.app, self.new, self.asked, self.file = app, new, asked, file
        self.settings = _settings()
        self.shell = self.window = None

    def run(self) -> int:
        if self.new and not self.asked and self.settings.value("quick/starting", "") == "yes":
            # The last start ended before anything was on screen, so something took the whole program down.
            self.new = self._again()
        if self.new:
            self._open_new()
        else:
            self._open_classic()
        code = self.app.exec()
        restart = None
        if self.shell:
            restart = self.shell.studio.restart
            self.shell.close()
        elif self.window:
            restart = self.window.restart
        if restart is not None:
            _start_again(restart)
        return code

    def _again(self) -> bool:
        from PySide6.QtWidgets import QMessageBox

        from . import theme

        theme.apply(self.app)
        box = QMessageBox(QMessageBox.Icon.Warning, "CleanFrame", "The new window did not open last time.",
                          QMessageBox.StandardButton.NoButton)
        box.setInformativeText("The classic window has all your projects and finished results too.")
        classic = box.addButton("Open the classic window", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Try the new one again", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is classic:
            self.settings.setValue("interface", "classic")
            self.settings.remove("quick/starting")
        return box.clickedButton() is not classic

    def _changed_over(self) -> bool:
        """Whether this is the first new window of somebody who used the classic one, without having asked for it."""
        used = any(self.settings.contains(k) for k in ("folder", "export_folder", "backend"))
        return used and not any(self.settings.contains(k) for k in ("interface", "quick/met"))

    def _open_new(self) -> None:
        from . import theme

        changed_over = not self.asked and self._changed_over()

        self.settings.setValue("quick/starting", "yes")
        self.settings.sync()
        try:
            from ..quick.app import colours, start

            theme.apply(self.app, colours())
            def shown() -> None:
                self.settings.remove("quick/starting")
                self.settings.setValue("quick/met", "yes")

            self.shell = start(self.file, shown, self._failed)
            if changed_over:
                self.shell.studio.introduce()
        except Exception as exc:
            log.exception("The new window could not start")
            self._failed(f"{type(exc).__name__}: {exc}")

    def _failed(self, text: str) -> None:
        from PySide6.QtWidgets import QMessageBox

        from . import theme

        log.error("The new window could not start: %s", text)
        self.settings.remove("quick/starting")
        self.app.setQuitOnLastWindowClosed(False)
        if self.shell:
            self.shell.close()
            self.shell = None
        theme.apply(self.app)
        box = QMessageBox(QMessageBox.Icon.Warning, "CleanFrame", "The new window cannot be shown on this computer.",
                          QMessageBox.StandardButton.NoButton)
        box.setInformativeText("The classic window opens instead. It has all your projects and finished results.\n\n"
                               "The usual reason is the graphics driver. Updating it often helps.")
        box.setDetailedText(text)
        box.addButton("Open the classic window", QMessageBox.ButtonRole.AcceptRole)
        always = box.addButton("Always use the classic window", QMessageBox.ButtonRole.ActionRole)
        box.exec()
        if box.clickedButton() is always:
            self.settings.setValue("interface", "classic")
        self._open_classic()
        self.app.setQuitOnLastWindowClosed(True)

    def _open_classic(self) -> None:
        from . import theme
        from .window import Window

        theme.apply(self.app)
        self.window = Window()
        self.window.show()
        self.window.started()
        if self.file:
            self.window.open(self.file)


def _start_again(arguments: list[str]) -> None:
    """A new process, because the two windows need different settings in Qt from the start."""
    import subprocess

    program = [sys.executable] if paths.frozen() else [sys.executable, "-m", "cleanframe"]
    log.info("Starting again with %s", arguments[:1])
    subprocess.Popen([*program, *arguments], close_fds=True)
