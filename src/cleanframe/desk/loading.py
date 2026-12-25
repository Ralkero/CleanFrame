"""Work that takes a moment and must not hold up a window."""

from __future__ import annotations

import logging

from PySide6.QtCore import QThread, Signal

from ..errors import CleanFrameError
from . import opening
from .opening import VideoMissing

log = logging.getLogger(__name__)


class Loader(QThread):
    """Reads a video's or project's details."""

    loaded = Signal(object)
    failed = Signal(str)
    missing = Signal(str)  # The project's video is not where it was.

    def __init__(self, path: str, video: str = "") -> None:
        super().__init__()
        self.path, self.video = path, video

    def run(self) -> None:
        try:
            self.loaded.emit(opening.open_file(self.path, self.video))
        except VideoMissing as exc:
            self.missing.emit(str(exc))
        except CleanFrameError as exc:
            self.failed.emit(exc.full_text())
        except Exception as exc:
            log.exception("Could not open a file")
            self.failed.emit(f"This file could not be opened.\n\nDetails: {type(exc).__name__}: {exc}")
