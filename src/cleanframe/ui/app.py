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
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        if about.kind() == "installed":
            ctypes.windll.kernel32.CreateMutexW(None, False, MUTEX)  # Released when the process ends.

    from PySide6.QtWidgets import QApplication

    from . import theme
    from .window import Window

    app = QApplication(sys.argv[:1])
    app.setApplicationName("CleanFrame")
    app.setApplicationVersion(__version__)
    app.setWindowIcon(theme.app_icon())
    theme.apply(app)
    window = Window()
    window.show()
    window.started()
    if argv:
        window.open(argv[0])
    return app.exec()
