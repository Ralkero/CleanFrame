"""Progress on the app's button in the Windows taskbar. Elsewhere this does nothing."""

from __future__ import annotations

import ctypes
import logging
import os
import sys
import uuid

log = logging.getLogger(__name__)
NONE, UNKNOWN, NORMAL, ERROR, PAUSED = 0, 1, 2, 4, 8  # As Windows calls them: TBPF_...
_CLASS = "56FDF344-FD6D-11D0-958A-006097C9A090"
_INTERFACE = "EA1AFB91-9E28-4B86-90E9-9E9F8A5EEFAF"  # ITaskbarList3
_INIT, _SET_VALUE, _SET_STATE = 3, 9, 10  # Places in its table of functions.


class Taskbar:
    """Belongs to the thread that made it. It only talks to Windows when something changed."""

    def __init__(self) -> None:
        self._it, self._shown = None, (NONE, -1)
        if sys.platform != "win32" or os.environ.get("CLEANFRAME_SILENT"):
            return
        try:
            ole = ctypes.OleDLL("ole32")
            try:
                ole.CoInitialize(None)
            except OSError:
                pass  # Qt did that already, in its own way.
            it = ctypes.c_void_p()
            ole.CoCreateInstance(self._guid(_CLASS), None, 1, self._guid(_INTERFACE), ctypes.byref(it))
            self._it = it
            self._call(_INIT)
        except OSError as exc:
            log.info("No progress on the taskbar: %s", exc)
            self._it = None

    @staticmethod
    def _guid(text: str):
        return ctypes.create_string_buffer(uuid.UUID(text).bytes_le, 16)

    def _call(self, place: int, *args) -> None:
        table = ctypes.cast(self._it, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        kinds = [ctypes.c_void_p, *(type(a) for a in args)]
        ctypes.WINFUNCTYPE(ctypes.HRESULT, *kinds)(table[place])(self._it, *args)

    def show(self, window: int, state: int, share: float = 0.0) -> None:
        now = state, round(share * 200) if state in (NORMAL, PAUSED, ERROR) else -1
        if self._it is None or not window or now == self._shown:
            return
        try:
            handle = ctypes.c_void_p(window)
            if now[1] >= 0:
                self._call(_SET_VALUE, handle, ctypes.c_ulonglong(max(1, now[1])), ctypes.c_ulonglong(200))
            if now[0] != self._shown[0] or now[1] >= 0:
                self._call(_SET_STATE, handle, ctypes.c_int(state))
            self._shown = now
        except OSError:
            log.info("The taskbar did not take the progress", exc_info=True)
            self._it = None
