"""Runs a command on a Windows desktop of its own, which nobody sees, and waits for it.

    python tools/hidden_desktop.py python packaging/test_app.py ...

The windows of the command, and of everything it starts, are real ones, but they never appear on a screen, take the
keyboard or show up in the task bar.
"""

import ctypes
import subprocess
import sys
from ctypes import wintypes as w


class Startup(ctypes.Structure):
    _fields_ = [("cb", w.DWORD), ("reserved", w.LPWSTR), ("desktop", w.LPWSTR), ("title", w.LPWSTR),
                *((n, w.DWORD) for n in ("x", "y", "width", "height", "columns", "rows", "fill", "flags")),
                ("show", w.WORD), ("reserved2", w.WORD), ("reserved3", ctypes.c_void_p),
                ("stdin", w.HANDLE), ("stdout", w.HANDLE), ("stderr", w.HANDLE)]


class Process(ctypes.Structure):
    _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]


def run(command: list[str], name: str = "CleanFrameTest") -> int:
    user, kernel = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    user.CreateDesktopW.restype = w.HANDLE
    user.CreateDesktopW.argtypes = [w.LPCWSTR, w.LPCWSTR, ctypes.c_void_p, w.DWORD, w.DWORD, ctypes.c_void_p]
    kernel.GetStdHandle.restype = w.HANDLE
    kernel.SetHandleInformation.argtypes = [w.HANDLE, w.DWORD, w.DWORD]
    kernel.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
    kernel.GetExitCodeProcess.argtypes = [w.HANDLE, ctypes.POINTER(w.DWORD)]
    user.GetProcessWindowStation.restype = w.HANDLE
    user.GetUserObjectInformationW.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.c_void_p]
    station = ctypes.create_unicode_buffer(256)  # "WinSta0" for a person, something else for a service.
    user.GetUserObjectInformationW(user.GetProcessWindowStation(), 2, station, 512, None)
    desktop = user.CreateDesktopW(name, None, None, 0, 0x10000000, None)
    if not desktop:
        raise ctypes.WinError(ctypes.get_last_error())
    handles = [kernel.GetStdHandle(w.DWORD(n)) for n in (-10 & 0xFFFFFFFF, -11 & 0xFFFFFFFF, -12 & 0xFFFFFFFF)]
    for handle in handles:
        kernel.SetHandleInformation(handle, 1, 1)
    start = Startup(cb=ctypes.sizeof(Startup), desktop=f"{station.value}\\{name}", flags=0x100, stdin=handles[0],
                    stdout=handles[1], stderr=handles[2])
    process = Process()
    if not kernel.CreateProcessW(None, ctypes.create_unicode_buffer(subprocess.list2cmdline(command)), None, None, True,
                                 0, None, None, ctypes.byref(start), ctypes.byref(process)):
        raise ctypes.WinError(ctypes.get_last_error())
    kernel.WaitForSingleObject(process.process, 0xFFFFFFFF)
    code = w.DWORD()
    kernel.GetExitCodeProcess(process.process, ctypes.byref(code))
    return ctypes.c_int32(code.value).value


if __name__ == "__main__":
    sys.stdout.flush()
    sys.exit(run(sys.argv[1:]))
