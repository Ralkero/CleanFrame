"""Tests the finished Windows files the way a user meets them: separate programs, real windows, clean surroundings.

    python tools/hidden_desktop.py python packaging/test_app.py --app dist/CleanFrame [--portable ZIP] [--setup EXE]
                                          [--engine HOME] [--only NAME ...] [--report FILE]

Every test gets a made-up user profile, and a search path with nothing but Windows itself, so nothing that happens to
be installed on this computer can help. ``--engine`` names a CleanFrame data folder with an AI engine and models; then
the AI tests run too. ``--setup`` really installs and removes the app for the current user.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import warnings
import winreg
import zipfile
from pathlib import Path

warnings.filterwarnings("ignore")

import av
import numpy as np
import psutil
import win32api
import win32con
import win32gui
import win32process
import win32ui
from PIL import Image
from pywinauto import Application
from win32com.shell import shell, shellcon

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import isolated
from isolated import real_homes

isolated.enter()  # For this program. The apps it starts get profiles of their own, see ``World``.
from cleanframe.evaluation import synth
from cleanframe.media import probe

ODD = "Räumlich Ünï 数 (test)"  # Spaces, brackets and letters that are not in the Windows code page.
WINDOWS = os.environ["SystemRoot"]
UNINSTALL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{3E1C6F0B-6B0B-4C43-9E0F-6C1B8E1F6A52}_is1"
AREA = (90, 180, 336, 225)  # Around the caption, in video pixels.


class Failed(Exception):
    pass


def check(good, text: str) -> None:
    if not good:
        raise Failed(text)


def until(condition, seconds: float, what: str):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if found := condition():
            return found
        time.sleep(0.1)
    raise Failed(f"waited {seconds} s in vain for: {what}")


class World:
    """A user profile of its own."""

    def __init__(self, root: Path) -> None:
        self.root, self.profile = root, root / "profile"
        for name in ("AppData/Local/Temp", "AppData/Roaming", "Desktop", "Videos"):
            (self.profile / name).mkdir(parents=True, exist_ok=True)
        local = self.profile / "AppData/Local"
        self.env = {"SystemRoot": WINDOWS, "SystemDrive": WINDOWS[:2], "windir": WINDOWS,
                    "ComSpec": f"{WINDOWS}\\System32\\cmd.exe",
                    "PATH": f"{WINDOWS}\\System32;{WINDOWS}", "USERPROFILE": str(self.profile), "USERNAME": "somebody",
                    "LOCALAPPDATA": str(local), "APPDATA": str(self.profile / "AppData/Roaming"),
                    "TEMP": str(local / "Temp"), "TMP": str(local / "Temp"),
                    "NUMBER_OF_PROCESSORS": os.environ.get("NUMBER_OF_PROCESSORS", "4"),
                    "PROCESSOR_ARCHITECTURE": "AMD64",
                    # The profile above is enough. Should anything find the real one all the same, it is told off.
                    "CLEANFRAME_SILENT": "1", "CLEANFRAME_KEEP_OUT": os.pathsep.join(map(str, real_homes()))}

    @property
    def home(self) -> Path:
        return self.profile / ".cleanframe"

    def run(self, program: Path, *args, seconds: float = 120, cwd=None) -> subprocess.CompletedProcess:
        return subprocess.run([str(program), *map(str, args)], env=self.env, capture_output=True, text=True,
                              encoding="utf-8", timeout=seconds, cwd=cwd or self.root)


def family(pid: int) -> list[psutil.Process]:
    try:
        parent = psutil.Process(pid)
        return [parent, *parent.children(recursive=True)]
    except psutil.NoSuchProcess:
        return []


class Window:
    """CleanFrame.exe, operated through what Windows offers to screen readers, and with mouse messages."""

    pictures = Path(tempfile.gettempdir())  # Of failures.
    KIND: tuple[str, ...] = ("--legacy",)
    TOP = {"auto_id": "QApplication.Window"}
    MARGIN = 0  # Around the fitted picture.

    def __init__(self, world: World, app: Path, *args, setup_seen: bool = True, home: Path | None = None) -> None:
        self.home = home or world.home
        if setup_seen and not (self.home / "settings.ini").exists():
            self.home.mkdir(parents=True, exist_ok=True)
            (self.home / "settings.ini").write_text("[setup]\nseen=test\n[updates]\nauto=false\n", "utf-8")
        self.started = time.monotonic()
        self.process = subprocess.Popen([str(app / "CleanFrame.exe"), *self.KIND, *map(str, args)], env=world.env,
                                        cwd=WINDOWS)
        self.app = Application(backend="uia").connect(process=self.process.pid, timeout=60)
        self.top = self.app.window(**self.TOP)
        until(lambda: self.top.exists() and self.top.is_visible(), 60, "the window")
        self.seconds = time.monotonic() - self.started

    def __enter__(self):
        return self

    def __exit__(self, kind, *_rest) -> None:
        if kind:
            try:
                Window.pictures.mkdir(parents=True, exist_ok=True)
                self.picture(file := Window.pictures / f"failure {int(time.time())}.png")
                print("    picture of the failure:", file, "\n    on screen:", self.words().replace("\n", " | "))
            except Exception:
                pass
        for p in family(self.process.pid):
            try:
                p.kill()
            except psutil.NoSuchProcess:
                pass

    def controls(self, kind: str | None = None):
        out = []
        for window in self.app.windows():
            out += [window, *window.descendants(**({"control_type": kind} if kind else {}))]
        return out

    def find(self, name: str, kind: str | None = None, seconds: float = 20):
        def look():
            try:
                return next((c for c in self.controls(kind) if c.window_text() == name), None)
            except Exception:  # The window changed while it was read.
                return None
        return until(look, seconds, f"“{name}”")

    def press(self, name: str, seconds: float = 20) -> None:
        """Click on it with the mouse."""
        control = self.find(name, None, seconds)
        until(control.is_enabled, seconds, f"“{name}” to be possible")
        r = control.rectangle()
        x, y = (r.left + min(r.right, r.left + 300)) // 2, (r.top + r.bottom) // 2
        self.mouse([(x, y)])

    def window_at(self, x: int, y: int) -> int:
        """The topmost window of the app there: a dialog or a menu is a window of its own."""
        found = []

        def look(handle, _x):
            left, top, right, bottom = win32gui.GetWindowRect(handle)
            if win32gui.IsWindowVisible(handle) and left <= x < right and top <= y < bottom and \
                    win32process.GetWindowThreadProcessId(handle)[1] == self.process.pid:
                found.append(handle)

        win32gui.EnumWindows(look, None)  # From the front to the back.
        check(found, f"no window at {x}, {y}")
        return found[0]

    def choose(self, box, entry: str) -> str:
        """Open a list, given by name or as a control, and click on the entry that starts like this."""
        r = (self.find(box, "ComboBox") if isinstance(box, str) else box).rectangle()
        self.mouse([((r.left + r.right) // 2, (r.top + r.bottom) // 2)])
        names = until(lambda: [n for n in self.names("ListItem") if n.startswith(entry)], 10, f"“{entry}” in the list")
        self.press(names[0])
        return names[0]

    def names(self, kind: str) -> list[str]:
        try:
            return [c.window_text() for c in self.controls(kind)]
        except Exception:  # The window changed or closed while it was read.
            return []

    def words(self) -> str:
        return "\n".join(self.names("Text"))

    def wait_words(self, pattern: str, seconds: float = 60) -> str:
        found = until(lambda: re.search(pattern, self.words()), seconds, f"the text “{pattern}”")
        return found[0]

    def view(self):
        return next(c for c in self.top.descendants() if c.element_info.automation_id.endswith("Viewport")).rectangle()

    def fitted(self) -> tuple[float, float, float]:
        """Where the test clip is on the screen, and how large."""
        r = self.view()
        scale = min((r.width() - self.MARGIN) / 426, (r.height() - self.MARGIN) / 240)
        return r.left + (r.width() - 426 * scale) / 2, r.top + (r.height() - 240 * scale) / 2, scale

    def drag(self, area) -> None:
        """Paint with the chosen tool. ``area`` is in video pixels of the test clip, 426 by 240."""
        left, top, scale = self.fitted()
        self.mouse([(left + area[0] * scale, top + area[1] * scale), (left + area[2] * scale, top + area[3] * scale)])

    def mouse(self, points) -> None:
        """Press at the first point, move to the last and release."""
        handle = self.window_at(*(int(v) for v in points[0]))
        spots = [win32gui.ScreenToClient(handle, (int(x), int(y))) for x, y in points]
        a, b = spots[0], spots[-1]
        steps = [(a[0] + (b[0] - a[0]) * k // 10, a[1] + (b[1] - a[1]) * k // 10) for k in range(11)] if a != b else [a]
        win32gui.PostMessage(handle, win32con.WM_MOUSEMOVE, 0, win32api.MAKELONG(*a))
        win32gui.PostMessage(handle, win32con.WM_LBUTTONDOWN, win32con.MK_LBUTTON, win32api.MAKELONG(*a))
        for spot in steps[1:]:
            win32gui.PostMessage(handle, win32con.WM_MOUSEMOVE, win32con.MK_LBUTTON, win32api.MAKELONG(*spot))
            time.sleep(0.02)
        win32gui.PostMessage(handle, win32con.WM_LBUTTONUP, 0, win32api.MAKELONG(*steps[-1]))
        time.sleep(0.4)

    def picture(self, file: Path, window=None) -> None:
        handle = (window or self.top.wrapper_object()).handle
        left, top, right, bottom = win32gui.GetClientRect(handle)
        source = win32ui.CreateDCFromHandle(win32gui.GetWindowDC(handle))
        memory, bitmap = source.CreateCompatibleDC(), win32ui.CreateBitmap()
        bitmap.CreateCompatibleBitmap(source, right - left, bottom - top)
        memory.SelectObject(bitmap)
        ctypes.windll.user32.PrintWindow(handle, memory.GetSafeHdc(), 3)
        info = bitmap.GetInfo()
        Image.frombuffer("RGB", (info["bmWidth"], info["bmHeight"]), bitmap.GetBitmapBits(True), "raw", "BGRX", 0,
                         1).save(file)

    def workers(self) -> list[psutil.Process]:
        def is_worker(p: psutil.Process) -> bool:
            try:
                return p.name() == "CleanFrameWorker.exe"
            except psutil.NoSuchProcess:  # It ended after the list was made.
                return False

        return [p for p in family(self.process.pid) if is_worker(p)]

    def close(self) -> None:
        """Like a click on the cross. Everything has to end by itself."""
        workers = [p.pid for p in self.workers()]
        win32gui.PostMessage(self.top.wrapper_object().handle, win32con.WM_CLOSE, 0, 0)
        for _ in range(20):
            if self.process.poll() is not None:
                break
            for answer in {"Stop and close", "Don't save"} & set(self.names("Button")):
                try:
                    self.press(answer, 2)
                except Failed:
                    pass  # It was closing already.
            time.sleep(0.3)
        code = self.process.wait(30)
        check(code == 0, f"CleanFrame.exe ended with code {code}")
        until(lambda: not any(psutil.pid_exists(p) for p in workers), 15, "the worker to end with the window")
        log = (self.home / "logs/app.log").read_text("utf-8")
        check("Traceback" not in log and " ERROR " not in log, f"errors in app.log:\n{log[-1500:]}")


class NewWindow(Window):
    KIND = ("--new",)
    TOP = {"title_re": ".*CleanFrame.*", "top_level_only": True}
    MARGIN = 20

    def __init__(self, world: World, app: Path, *args, **more) -> None:
        # Nothing is refreshed on a desktop that nobody sees, and Qt would wait for that.
        world.env["QT_D3D_NO_VBLANK_THREAD"] = "1"
        super().__init__(world, app, *args, **more)

    def view(self):
        return self.find("Picture").rectangle()


class PlainStart(NewWindow):
    """Without saying which window."""

    KIND = ()


# -- tests
class Tests:
    def __init__(self, args, root: Path) -> None:
        self.args, self.root, self.app = args, root, args.app
        self.numbers: dict[str, object] = {}
        self.clip = root / "Müller’s clip.mp4"
        frames = synth.moving_camera(50, 240, 426)
        synth.write_video(self.clip, synth.overlay(frames, *synth.caption(240, 426)))
        self.count = 0

    def world(self) -> World:
        self.count += 1
        return World(self.root / f"{self.count} {ODD}")

    def shot(self, window: Window, name: str) -> None:
        if self.args.pictures:
            self.args.pictures.mkdir(parents=True, exist_ok=True)
            window.picture(self.args.pictures / f"{name}.png")

    @staticmethod
    def check_picture(win: Window) -> None:
        """The caption is white with a black outline. Where it was, hardly any such pixels may be left."""
        file = Path(tempfile.gettempdir()) / "cleanframe-check.png"
        win.picture(file)
        shown = np.asarray(Image.open(file)).astype(int)
        whole = win.top.wrapper_object().rectangle()
        left, top, scale = win.fitted()
        left, top = left - whole.left, top - whole.top
        x0, y0, x1, y1 = (int(v) for v in (left + AREA[0] * scale, top + AREA[1] * scale, left + AREA[2] * scale,
                                           top + AREA[3] * scale))
        white = (shown[y0:y1, x0:x1].min(-1) > 235).mean()
        file.unlink()
        check(white < 0.005, f"the caption is still visible: {white:.1%} white")

    def test_terminal(self) -> None:
        """The worker program works by itself, from any folder, without an AI engine."""
        w, worker = self.world(), self.app / "CleanFrameWorker.exe"
        version = w.run(worker, "--version", cwd=WINDOWS)
        check(version.returncode == 0 and version.stdout.strip() == self.args.version, f"version: {version}")
        check("usage" in w.run(worker).stdout, "without arguments it should explain itself")
        doctor = w.run(worker, "doctor").stdout
        check(re.search(r"opencv\s+cpu\s+ready", doctor), doctor)
        check("needs an AI engine" in doctor, doctor)
        result = w.run(worker, "selftest")
        check(result.returncode == 0 and json.loads(result.stdout)["engines"]["opencv"]["ok"], f"{result}")
        check(not (w.home / "runtime").exists(), "asking must not create folders")

    def test_export_from_terminal(self) -> None:
        """Import, reconstruction and export through the packaged libraries, with every encoder. Sound is copied."""
        def sound(file: Path) -> list[bytes]:
            with av.open(str(file)) as video:
                return [bytes(p) for p in video.demux(audio=0) if p.size]

        w = self.world()
        for encoder in ("libx264", "libx265", "libsvtav1"):
            out = w.root / f"Ergebnis {encoder}.mp4"
            done = w.run(self.app / "CleanFrameWorker.exe", "clean", self.clip, out, "--rect", "90,175,250,55",
                         "--engine", "opencv", "--encoder", encoder)
            check(done.returncode == 0 and out.is_file(), f"{encoder}: {done.stdout[-500:]} {done.stderr[-1500:]}")
            (a, frames_a), (b, frames_b) = probe(self.clip), probe(out)
            check(len(frames_a) == len(frames_b) and (a.width, a.height) == (b.width, b.height), f"{encoder}: {b}")
            check(sound(self.clip) and sound(self.clip) == sound(out), f"{encoder}: the sound was changed")

    def test_sound_first(self) -> None:
        """Videos that store the sound before the pictures keep their last frames."""
        w = self.world()
        swapped, out = w.root / "sound first.mp4", w.root / "out.mp4"
        with av.open(str(self.clip)) as source, av.open(str(swapped), "w") as target:
            order = (source.streams.audio[0], source.streams.video[0])
            tracks = {s.index: target.add_stream_from_template(s) for s in order}
            for packet in source.demux():
                if packet.size:
                    packet.stream = tracks[packet.stream.index]
                    target.mux(packet)
        with av.open(str(swapped)) as video:
            check([s.type for s in video.streams] == ["audio", "video"], "the test video is not as it should be")
        done = w.run(self.app / "CleanFrameWorker.exe", "clean", swapped, out, "--rect", "90,175,250,55",
                     "--engine", "opencv", "--encoder", "libx264")
        check(done.returncode == 0 and out.is_file(), f"{done.stdout[-500:]} {done.stderr[-1500:]}")
        before, after = len(probe(swapped)[1]), len(probe(out)[1])
        check(before == after == 50, f"{after} of {before} frames were exported")

    def test_window(self) -> None:
        """Opens a video given as argument, runs one worker, closes without leaving anything."""
        w = self.world()
        with Window(w, self.app, self.clip) as win:
            self.numbers["first_start_s"] = round(win.seconds, 2)
            win.wait_words("Frame 1 of 50")
            names = sorted(p.name() for p in family(win.process.pid) if p.name() != "conhost.exe")  # Part of Windows.
            check(names == ["CleanFrame.exe", "CleanFrameWorker.exe"], f"{names}")
            consoles = []
            win32gui.EnumWindows(lambda h, _x: consoles.append(h) if win32gui.IsWindowVisible(h)
                                 and "Console" in win32gui.GetClassName(h) else None, None)
            check(not consoles, "a console window appeared")
            self.shot(win, "window")
            win.close()
        with Window(w, self.app) as win:
            self.numbers["second_start_s"] = round(win.seconds, 2)
            win.close()

    def test_basic_workflow(self) -> None:
        """Paint, undo, redo, preview and look at the picture, without AI."""
        w = self.world()
        with Window(w, self.app, self.clip) as win:
            win.wait_words("Frame 1 of 50")
            win.press("Rectangle")
            win.drag(AREA)
            win.wait_words("Not rendered yet")
            win.press("Undo")
            win.wait_words("Nothing is painted")
            win.press("Redo")
            win.wait_words("Not rendered yet")
            win.press("Preview clip")
            until(lambda: any((w.home / "results").rglob("*.run")), 90, "a stored result")
            win.wait_words("Done in", 30)
            self.shot(win, "preview")
            self.check_picture(win)
            win.close()

    def test_new_window(self) -> None:
        """The new window: open, paint, undo, preview, look, save nothing, and end everything."""
        w = self.world()
        with NewWindow(w, self.app, self.clip) as win:
            self.numbers["new_first_start_s"] = round(win.seconds, 2)
            win.find("Picture")
            win.press("Rectangle")
            win.drag(AREA)
            win.press("Undo")
            win.press("Redo")
            win.press("Preview 3 s", 40)
            until(lambda: any((w.home / "results").rglob("*.run")), 90, "a stored result")
            time.sleep(2)
            self.shot(win, "new window")
            self.check_picture(win)
            win.close()
        log = (w.home / "logs/app.log").read_text("utf-8")
        check("QML" not in log, log[-1500:])
        with NewWindow(w, self.app) as win:
            self.numbers["new_second_start_s"] = round(win.seconds, 2)
            win.close()

    def test_which_window(self) -> None:
        """The new window, unless the classic one was chosen."""

        def classic(win: Window) -> bool:
            return win.top.wrapper_object().element_info.automation_id == "QApplication.Window"

        for chosen, want in ((None, False), ("new", False), ("classic", True)):
            w = self.world()
            w.home.mkdir()
            (w.home / "settings.ini").write_text("[General]\n" + (f"interface={chosen}\n" if chosen else "") +
                                                 "[setup]\nseen=test\n[updates]\nauto=false\n", "utf-8")
            with PlainStart(w, self.app) as win:
                check(classic(win) == want, f"{chosen}: {'classic' if classic(win) else 'new'} window")
                win.close()

    def test_sound(self) -> None:
        """The new window finds the sound track, plays it through Windows, and draws its waveform."""
        w = self.world()
        del w.env["CLEANFRAME_SILENT"]  # Really through Windows, 80 dB below full volume.
        w.home.mkdir()
        (w.home / "settings.ini").write_text("[setup]\nseen=test\n[updates]\nauto=false\n[quick]\nvolume=0.01\n"
                                             'loop=\\"video\\"\n', "utf-8")
        # The clip lasts under two seconds, so it is set to repeat: without that a slow computer reaches its end
        # before the log has been read, and then there is nothing left to pause. The setting is written as the app
        # writes it (a text in quotes). Until 1.4D.1 it said ``loop=video``, which the app cannot read and ignores,
        # so the clip did not repeat and the test passed only where "Pause" was pressed within the clip's length.
        # Now "Pause" is looked for only after more than that length, on every computer: a clip that does not
        # repeat fails here always, and not once in a while on a slow machine.
        with NewWindow(w, self.app, self.clip) as win:
            win.find("Picture")
            until(lambda: any((w.home / "waveforms").rglob("*")), 30, "the waveform")
            win.press("Play")
            began = time.monotonic()
            log = w.home / "logs/app.log"
            found = until(lambda: re.search(r"Sound (?:plays|output).+", log.read_text("utf-8")), 15, "the sound")
            self.numbers["sound"] = found[0]  # A computer without an output says so there.
            check(found[0].startswith("Sound plays") or "CI" in os.environ, found[0])
            time.sleep(max(0.0, 3.0 - (time.monotonic() - began)))
            win.press("Pause")
            win.close()

    def test_worker_crash(self) -> None:
        """A worker that dies is replaced, and the window stays usable. Also at its smallest size."""
        w = self.world()
        with Window(w, self.app, self.clip) as win:
            win.wait_words("Frame 1 of 50")
            win32gui.MoveWindow(win.top.wrapper_object().handle, 0, 0, 100, 100, True)
            first = until(win.workers, 20, "a worker")[0]
            win.wait_words("Fast setting|ready|slowly", 60)  # It has said hello.
            first.kill()
            again = until(lambda: [p for p in win.workers() if p.pid != first.pid], 20, "a new worker")
            check(len(again) == 1, f"{again}")
            win.press("Rectangle")
            win.drag(AREA)
            win.press("Preview clip")
            until(lambda: any((w.home / "results").rglob("*.run")), 90, "a result from the new worker")
            win.wait_words("Done in", 60)
            win.close()

    def test_first_start(self) -> None:
        """The setup appears by itself once, recognises the computer, and can be skipped."""
        w = self.world()
        with Window(w, self.app, setup_seen=False) as win:
            win.wait_words("Welcome to CleanFrame")
            check("Processor" in win.words(), win.words())
            win.press("Next")
            win.wait_words("What should it be able to do")
            win.press("Skip for now")
            until(lambda: "What should it be able" not in win.words(), 20, "the setup to close")
            win.close()
        with Window(w, self.app, setup_seen=False) as win:
            time.sleep(2)
            check("Step 1 of 5" not in win.words(), "the setup came back")
            win.close()

    def test_about(self) -> None:
        w = self.world()
        with Window(w, self.app) as win:
            win.press("More")
            win.press("About CleanFrame…")
            win.wait_words(f"Version {re.escape(self.args.version)}")
            text = win.words()
            check(re.search(r"\b[0-9a-f]{12}\b", text), f"no commit: {text}")

    def test_broken_install(self) -> None:
        """A missing file is explained and logged instead of nothing happening."""
        w = self.world()
        copy = w.root / "broken"
        shutil.copytree(self.app, copy)
        (copy / "CleanFrameWorker.exe").unlink()
        with Window(w, copy) as win:
            win.wait_words("does not start", 30)
        check("could not be started" in (w.home / "logs/app.log").read_text("utf-8"), "not in the log")

    # -- portable
    def test_portable(self) -> None:
        """Runs from anywhere, keeps its data next to it, and survives being moved."""
        if not self.args.portable:
            return "skipped: no --portable"
        w = self.world()
        place = w.root / "My tools" / "CleanFrame"
        with zipfile.ZipFile(self.args.portable) as z:
            check(z.testzip() is None, "damaged zip")
            check({"CleanFrame.exe", "portable.json", "README.txt"} <= set(z.namelist()), "missing files")
            z.extractall(place)
        with Window(w, place, self.clip, home=place / "Data") as win:
            win.wait_words("Frame 1 of 50")
            win.press("Rectangle")
            win.drag(AREA)
            win.press("Preview clip")
            until(lambda: any((place / "Data/results").rglob("*.run")), 90, "a result")
            win.wait_words("Done in", 60)
            win.close()
        check(not w.home.exists(), "something was written to the user profile")
        moved = w.root / "moved to another place"
        place.rename(moved)
        with Window(w, moved, home=moved / "Data") as win:
            win.close()
        check(not w.home.exists() and any((moved / "Data/results").rglob("*.run")), "the data did not move along")

    def test_portable_read_only(self) -> None:
        """On a read-only disk it uses the shared folder instead of failing."""
        if not self.args.portable:
            return "skipped: no --portable"
        w = self.world()
        place = w.root / "read only"
        with zipfile.ZipFile(self.args.portable) as z:
            z.extractall(place)
        who = f"{os.environ['USERDOMAIN']}\\{os.environ['USERNAME']}"
        subprocess.run(["icacls", str(place), "/deny", f"{who}:(WD,AD)"], check=True, capture_output=True)
        try:
            with Window(w, place) as win:
                win.close()
            check(w.home.is_dir() and not (place / "Data").exists(), "it did not fall back")
        finally:
            subprocess.run(["icacls", str(place), "/remove:d", who], check=True, capture_output=True)

    # -- installer
    def install(self, place: Path, *options) -> None:
        log = self.root / "setup.log"
        done = subprocess.run([str(self.args.setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CURRENTUSER",
                               f"/DIR={place}", f"/LOG={log}", *options], timeout=300)
        check(done.returncode == 0, f"setup ended with {done.returncode}:\n{log.read_text('utf-8', 'replace')[-2000:]}")

    @staticmethod
    def registered() -> dict | None:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL) as key:
                return {(v := winreg.EnumValue(key, n))[0]: v[1] for n in range(winreg.QueryInfoKey(key)[1])}
        except OSError:
            return None

    def uninstall(self, world: World, place: Path, *options) -> None:
        program = next(place.glob("unins*.exe"))
        subprocess.run([str(program), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", *options], timeout=300,
                       # This program's own folders must not reach it, or it would delete those instead.
                       env={**{k: v for k, v in os.environ.items() if not k.startswith("CLEANFRAME_")},
                            **{k: v for k, v in world.env.items() if k.startswith("CLEANFRAME_")},
                            "USERPROFILE": str(world.profile)}, check=True)
        until(lambda: not place.exists() and self.registered() is None, 60, "the uninstaller")

    def test_installer(self) -> None:
        """Install without administrator rights, use, update, remove. Data survives unless it was ticked."""
        if not self.args.setup:
            return "skipped: no --setup"
        check(self.registered() is None, "CleanFrame is installed on this computer already, so this is not tried")
        # The installer refuses then, and so would the uninstaller at the end. Other tests must not run beside this one.
        check(not ctypes.windll.kernel32.OpenMutexW(0x100000, False, "CleanFrameIsRunning"), "CleanFrame is running")
        w = self.world()
        place = w.root / "Programme" / "CleanFrame"
        before = time.monotonic()
        spare = "CI" in os.environ  # On a person's computer, the icon could replace one that is there.
        self.install(place, "/TASKS=associate" + ",desktopicon" * spare)
        self.numbers["install_s"] = round(time.monotonic() - before, 1)
        try:
            info = self.registered()
            check(info and info["DisplayVersion"] == self.args.version, f"{info}")
            check(info["DisplayIcon"].lower() == str(place / "CleanFrame.exe").lower(), f"{info['DisplayIcon']}")
            menu = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/CleanFrame.lnk"
            check(menu.is_file(), "no entry in the start menu")
            icon = Path(shell.SHGetFolderPath(0, shellcon.CSIDL_DESKTOPDIRECTORY, None, 0)) / "CleanFrame.lnk"
            check(not spare or icon.is_file(), "no icon on the desktop")
            command = winreg.QueryValue(winreg.HKEY_CURRENT_USER,
                                        r"Software\Classes\CleanFrame.Project\shell\open\command")
            check(command == f'"{place / "CleanFrame.exe"}" "%1"', command)
            with Window(w, place, self.clip) as win:
                win.wait_words("Frame 1 of 50")
                win.press("Rectangle")
                win.drag(AREA)
                win.press("Preview clip")
                until(lambda: any((w.home / "results").rglob("*.run")), 90, "a result")
                win.wait_words("Done in", 60)
                win.close()
            results = sorted(p.name for p in (w.home / "results").rglob("*.run"))
            (place / "_internal/from an older version.dll").write_bytes(b"old")
            before = time.monotonic()
            self.install(place)
            self.numbers["update_s"] = round(time.monotonic() - before, 1)
            check(not (place / "_internal/from an older version.dll").exists(), "files of the old version are left")
            check(sorted(p.name for p in (w.home / "results").rglob("*.run")) == results, "the update changed results")
            with Window(w, place) as win:
                win.close()
        finally:
            self.uninstall(w, place)
        check(not place.exists(), f"left behind: {list(place.rglob('*'))[:5] if place.exists() else ''}")
        check(not menu.exists(), "the entry in the start menu is left")
        check(not spare or not icon.exists(), "the icon on the desktop is left")
        check(sorted(p.name for p in (w.home / "results").rglob("*.run")) == results, "removing it deleted results")
        self.install(place)
        (w.home / "my own.txt").write_text("mine")
        self.uninstall(w, place, "/COMPONENTS", "/DATA")
        check([p.name for p in w.home.iterdir()] == ["my own.txt"], f"left: {list(w.home.iterdir())}")

    # -- with an AI engine
    def with_engine(self) -> World:
        w = self.world()
        w.home.mkdir()
        (w.home / "storage.json").write_text(json.dumps({"components": str(self.args.engine.resolve())}), "utf-8")
        return w

    def test_ai_engine(self) -> None:
        """Every installed model really runs, in the packaged worker, on the device it should."""
        if not self.args.engine:
            return "skipped: no --engine"
        w = self.with_engine()
        before = time.monotonic()
        def files() -> set[Path]:
            return set(self.app.rglob("*"))

        mine = files()
        done = w.run(self.app / "CleanFrameWorker.exe", "selftest", seconds=600)
        check(files() == mine, f"files appeared in the app's folder: {sorted(files() - mine)[:3]}")
        self.numbers["self_test_with_empty_caches_s"] = round(time.monotonic() - before, 1)
        result = json.loads(done.stdout[done.stdout.index("{\n"):])
        self.numbers["self_test"] = result
        check(done.returncode == 0, json.dumps(result, indent=1))
        check(all(e["installed"] and e["ok"] for e in result["engines"].values()), json.dumps(result, indent=1))
        check(all(e["device"] == result["device"] for n, e in result["engines"].items() if n != "opencv"), f"{result}")

    def test_offline(self) -> None:
        """Everything works without a network once it is installed. Only updates say that they cannot be looked up."""
        if not self.args.engine:
            return "skipped: no --engine"
        w = self.with_engine()
        w.env |= {"HTTPS_PROXY": "http://127.0.0.1:9", "HTTP_PROXY": "http://127.0.0.1:9"}  # Leads nowhere.
        out = w.root / "out.mp4"
        done = w.run(self.app / "CleanFrameWorker.exe", "clean", self.clip, out, "--rect", "90,175,250,55", "--engine",
                     "lama", "--encoder", "libx264", seconds=600)
        check(done.returncode == 0 and out.is_file(), f"{done.stdout[-500:]} {done.stderr[-1500:]}")
        with Window(w, self.app) as win:
            win.press("More")
            win.press("Check for updates…")
            win.wait_words("could not be looked up", 40)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--app", type=lambda p: Path(p).resolve(), required=True)
    for name in ("portable", "setup", "engine", "report", "pictures"):
        parser.add_argument(f"--{name}", type=lambda p: Path(p).resolve())
    parser.add_argument("--only", nargs="*", default=[])
    args = parser.parse_args()
    source = Path(__file__).parents[1] / "src/cleanframe/__init__.py"
    args.version = re.search(r'__version__ = "(.+)"', source.read_text("utf-8"))[1]
    root = Path(tempfile.mkdtemp(prefix="cf-"))
    tests = Tests(args, root)
    Window.pictures = args.pictures or Window.pictures
    results, bad = {}, 0
    for name in [n for n in vars(Tests) if n.startswith("test_")]:
        short = name.removeprefix("test_")
        if args.only and short not in args.only:
            continue
        before = time.monotonic()
        try:
            note = getattr(tests, name)()
            outcome = note or "passed"
        except Exception as exc:
            bad += 1
            outcome = f"FAILED: {exc if isinstance(exc, Failed) else traceback.format_exc()}"
        seconds = round(time.monotonic() - before, 1)
        results[short] = {"outcome": outcome, "seconds": seconds}
        print(f"{short:22} {seconds:6.1f} s  {outcome}", flush=True)
    if args.report:
        args.report.write_text(json.dumps({"version": args.version, "tests": results, "numbers": tests.numbers},
                                          indent=1), "utf-8")
    print(json.dumps({k: v for k, v in tests.numbers.items() if k != "self_test"}))
    shutil.rmtree(root, ignore_errors=True)
    print(f"{bad} failed" if bad else "all passed")
    return bad


if __name__ == "__main__":
    assert np  # Used by synth.
    sys.exit(main())
