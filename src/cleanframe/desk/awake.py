"""Keeps the computer from going to sleep by itself while work is going on. The screen may still switch off.

This is a request to the system that ends with the process at the latest. No power setting is changed.
"""

from __future__ import annotations

import logging
import sys

log = logging.getLogger(__name__)
_CONTINUOUS, _SYSTEM = 0x80000000, 0x00000001


class Awake:
    def __init__(self) -> None:
        self.on = False
        self._cookie: int | None = None  # On Linux.

    def set(self, on: bool, why: str = "Rendering") -> None:
        """Call it from one thread only: Windows remembers the request for each thread."""
        if on == self.on:
            return
        try:
            done = self._windows(on) if sys.platform == "win32" else self._linux(on, why)
        except Exception:  # Never a reason to stop working.
            log.info("Sleep could not be held off", exc_info=True)
            done = False
        self.on = on and done

    @staticmethod
    def _windows(on: bool) -> bool:
        import ctypes

        return bool(ctypes.windll.kernel32.SetThreadExecutionState(
            ctypes.c_uint(_CONTINUOUS | (_SYSTEM if on else 0))))

    def _linux(self, on: bool, why: str) -> bool:
        from PySide6.QtDBus import QDBusConnection, QDBusInterface

        name = "org.freedesktop.ScreenSaver"
        service = QDBusInterface(name, "/org/freedesktop/ScreenSaver", name, QDBusConnection.sessionBus())
        if on:
            reply = service.call("Inhibit", "CleanFrame", why).arguments()
            self._cookie = reply[0] if reply and isinstance(reply[0], int) else None
            return self._cookie is not None
        if self._cookie is not None:
            service.call("UnInhibit", self._cookie)
            self._cookie = None
        return True
