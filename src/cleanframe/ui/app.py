"""Starting the desktop app."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler

from PySide6.QtWidgets import QApplication

from .. import paths
from . import theme
from .window import Window

FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def run(argv: list[str]) -> int:
    handler = RotatingFileHandler(paths.logs_dir() / "app.log", maxBytes=1 << 20, backupCount=2, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[handler], format=FORMAT)
    sys.excepthook = lambda *exc: logging.getLogger("cleanframe").error("Unhandled error", exc_info=exc)
    app = QApplication(sys.argv[:1])
    app.setApplicationName("CleanFrame")
    app.setWindowIcon(theme.icon("film"))
    theme.apply(app)
    window = Window()
    window.show()
    if argv:
        window.open(argv[0])
    return app.exec()
