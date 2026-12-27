"""Folders of their own for tests, measurements, pictures and everything else that runs CleanFrame automatically.

    import isolated
    home = isolated.enter()                      # A new folder, deleted at the end.
    home = isolated.enter(folder)                # A folder that stays.
    home = isolated.enter(models=True)           # With the AI engine and models that are installed, for reading only.

Call it before anything of CleanFrame or Qt is imported. Afterwards settings, recent files, recovery copies, the queue,
results, caches, logs, waveforms and Qt's own files are all inside that folder, for this process and for all it starts:
the worker, a second window, the packaged app. Whatever still tries to change the real data ends with an error at once,
see ``cleanframe.guard``, which also says what it cannot see.

Because of that there is a second check that does not depend on the first: ``enter`` records what is in the real data
folders (names, sizes, times and rights; installed engines and models are only listed), and when the program ends it
looks again. Anything new, gone or different is printed as ``PROTECTED DATA CHANGED`` and the program ends with exit
code 3. It cannot tell who made the change: using the installed CleanFrame while a tool runs looks the same.
``python tools/isolated.py`` prints what is protected.
"""

from __future__ import annotations

import atexit
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# CLEANFRAME_SOURCE names the ``src`` folder of another version, to run today's tests and tools against it:
# that is how a test is shown to fail with the code from before a correction.
SOURCE = Path(os.environ.get("CLEANFRAME_SOURCE") or ROOT / "src")
if (SOURCE / "cleanframe").is_dir():
    sys.path.insert(0, str(SOURCE))
SHARED = ROOT / "build" / "dev-cache"  # Kept between runs, because making it again takes minutes: compiled GPU kernels.
MOVED = {"CLEANFRAME_RESULTS": "results", "CLEANFRAME_TEMP": "temp", "CLEANFRAME_CACHE": "cache"}


def real_homes() -> list[Path]:
    """Where a person's CleanFrame keeps its data on this computer, whatever the environment says now."""
    found = [Path(os.path.expanduser("~")) / ".cleanframe"]
    if os.name == "nt":
        import ctypes

        # USERPROFILE may have been changed by whoever started this. Windows itself knows better.
        size, token = ctypes.c_ulong(260), ctypes.c_void_p()
        name = ctypes.create_unicode_buffer(size.value)
        advapi, kernel = ctypes.WinDLL("advapi32"), ctypes.WinDLL("kernel32")
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        advapi.OpenProcessToken.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_void_p)]
        if advapi.OpenProcessToken(kernel.GetCurrentProcess(), 8, ctypes.byref(token)):
            if ctypes.WinDLL("userenv").GetUserProfileDirectoryW(token, name, ctypes.byref(size)):
                found.append(Path(name.value) / ".cleanframe")
            kernel.CloseHandle(token)
    else:
        found.append(Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "cleanframe")
    return list(dict.fromkeys(found))


def variables(home: Path) -> dict[str, str]:
    """The environment for a program that must stay inside ``home``."""
    return {"CLEANFRAME_HOME": str(home), **{k: str(home / v) for k, v in MOVED.items()},
            "CLEANFRAME_KEEP_OUT": os.pathsep.join(map(str, real_homes())),
            # Qt keeps these in the user's local application data, whatever CLEANFRAME_HOME says.
            "QML_DISK_CACHE_PATH": str(SHARED / "qml"), "QSG_RHI_DISABLE_DISK_CACHE": "1",
            "QT_DISABLE_SHADER_DISK_CACHE": "1", "CLEANFRAME_SILENT": "1",  # Nobody should hear a test.
            "PYTHONUTF8": "1"}


def installed() -> Path | None:
    """The folder with the AI engine and models that a person installed, if there is one."""
    for home in real_homes():
        try:
            chosen = json.loads((home / "storage.json").read_text("utf-8")).get("components")
        except (OSError, ValueError, AttributeError):
            chosen = None
        folder = Path(chosen) if chosen else home
        if (folder / "models").is_dir() or (folder / "runtime").is_dir():
            return folder
    return None


def kernels() -> dict[str, str]:
    """Compiled kernels for the graphics card, in a folder of the development copy. The first time it is filled from
    what is on this computer already, which is only read."""
    root = SHARED / "gpu-kernels"
    if not root.is_dir():
        root.parent.mkdir(parents=True, exist_ok=True)
        partial = Path(tempfile.mkdtemp(prefix="kernels-", dir=root.parent))
        for home in real_homes():
            if (home / "gpu-kernels").is_dir():
                shutil.copytree(home / "gpu-kernels", partial, dirs_exist_ok=True)
        try:
            partial.rename(root)
        except OSError:  # Another process was faster.
            shutil.rmtree(partial, ignore_errors=True)
    return {"ROCFFT_RTC_CACHE_PATH": str(root / "rocfft.db"), "MIOPEN_CUSTOM_CACHE_DIR": str(root / "miopen"),
            "MIOPEN_USER_DB_PATH": str(root / "miopen-db"), "AMD_COMGR_CACHE_DIR": str(root / "comgr")}


def lend(home: Path, components: Path | None = None) -> bool:
    """Let ``home`` use models and engines from elsewhere. They are only read, never copied."""
    components = components or installed()
    if components is None:
        return False
    home.mkdir(parents=True, exist_ok=True)
    (home / "storage.json").write_text(json.dumps({"components": str(components)}), "utf-8")
    return True


class Snapshot:
    """What is in some folders at one moment, to find out later whether anything changed. This does not depend on
    how a change was made, so it also finds what the watching above cannot see.

    ``shallow``: names of folders directly inside that are only listed, not looked into, because they are huge and
    only ever read (installed engines and models)."""

    def __init__(self, folders, shallow: tuple[str, ...] = ()) -> None:
        self.folders = [os.fspath(f) for f in folders]
        self.shallow = {s.lower() for s in shallow}
        self.before = self._look()

    def _look(self) -> dict[str, tuple]:
        found: dict[str, tuple] = {}
        for root in self.folders:
            try:
                first = os.lstat(root)
            except OSError:
                found[root] = ("missing",)
                continue
            found[root] = ("folder", first.st_mode)
            todo = [root]
            while todo:
                folder = todo.pop()
                try:
                    entries = sorted(os.scandir(folder), key=lambda e: e.name)
                except OSError as exc:
                    found[folder] = ("unreadable", type(exc).__name__)
                    continue
                for entry in entries:
                    try:
                        s = entry.stat(follow_symlinks=False)
                    except OSError:
                        found[entry.path] = ("unreadable",)
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        found[entry.path] = ("folder", s.st_mode)
                        if not (folder == root and entry.name.lower() in self.shallow):
                            todo.append(entry.path)
                    else:
                        found[entry.path] = ("file", s.st_size, s.st_mtime_ns, s.st_mode)
        return found

    def changes(self) -> list[str]:
        """One line for everything that is new, gone or different. Empty if nothing is."""
        now, out = self._look(), []
        for path in sorted(set(self.before) | set(now)):
            was, here = self.before.get(path), now.get(path)
            if was != here:
                out.append(f"{'new' if was is None else 'gone' if here is None else 'changed'}: {path}")
        return out


PICTURE: Snapshot | None = None  # The real data, at the moment this program entered.
CHANGED = 3  # The exit code of a program during which the real data changed.


def changed() -> list[str]:
    """What is different in the real data folders since ``enter``."""
    return PICTURE.changes() if PICTURE is not None else []


def _look_again() -> None:
    different = changed()
    if not different:
        return
    lines = ["PROTECTED DATA CHANGED while this program ran. It was not stopped, so it happened in a way that Python",
             "does not report, or CleanFrame itself was used in the meantime:", *(f"  {d}" for d in different[:40])]
    if len(different) > 40:
        lines.append(f"  and {len(different) - 40} more")
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except (OSError, ValueError, AttributeError):
            pass
    try:
        print("\n".join(lines), file=sys.stderr, flush=True)
        if report := os.environ.get("CLEANFRAME_KEEP_OUT_REPORT"):
            with open(report, "a", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
    finally:
        os._exit(CHANGED)


def enter(home: str | Path | None = None, *, models: bool | Path = False) -> Path:
    global PICTURE
    if PICTURE is None:
        PICTURE = Snapshot([str(r) for r in real_homes()], shallow=("models", "runtime"))
        atexit.register(_look_again)  # Registered first, so it runs last, after everything else has cleaned up.
    if home is None:
        home = Path(tempfile.mkdtemp(prefix="cleanframe-alone-"))
        atexit.register(shutil.rmtree, home, ignore_errors=True)
    home = Path(home).resolve()
    if any(home == r or r in home.parents or home in r.parents for r in real_homes()):
        raise SystemExit(f"{home} is, or contains, a person's real CleanFrame data. Choose another folder.")
    home.mkdir(parents=True, exist_ok=True)
    os.environ.update(variables(home))
    from cleanframe import guard

    guard.keep_out([str(r) for r in real_homes()])
    if models and lend(home, models if isinstance(models, Path) else None):
        os.environ.update(kernels())
    return home


if __name__ == "__main__":
    print("Never written to:", *real_homes(), sep="\n  ")
    print("Installed AI engine and models:", installed() or "none")
