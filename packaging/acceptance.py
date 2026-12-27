"""The acceptance workflow, done with the finished app: 34 steps with a 4K film, two sound tracks, the AI engine and
the card, a queue that survives closing, several videos at once, and both windows.

    python tools/hidden_desktop.py python packaging/acceptance.py --app dist/CleanFrame --films FOLDER --out FOLDER

The app is only operated from outside, through what Windows offers to screen readers and with mouse and key messages,
and judged by what it shows, saves, exports and really sends to the speakers. ``--films`` comes from
``tools/acceptance_films.py``: a 4K film of 20 seconds and two smaller ones of 4 seconds. Beeps are at every whole
second in the first sound track and at every half in the second: 14 kHz, 6 ms, 30 dB below full volume. A version of the
pictures without text can be computed, so repairs are measured.

Settings, results and queue are in a user profile made for this. AI models and the engine are read from where they are
installed.
"""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import json
import re
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / p) for p in ("packaging", "tools", "tests", "experiments/frontend/tools")]

import footage  # noqa: E402
import isolated  # noqa: E402
import numpy as np  # noqa: E402
import psutil  # noqa: E402
import test_app as t  # noqa: E402  This also makes a home of its own for this program.
import win32api  # noqa: E402
import win32con  # noqa: E402
import win32gui  # noqa: E402
import win32process  # noqa: E402
from clips import BEEP, CLICK, TONE  # noqa: E402
from loopback import Loopback  # noqa: E402
from PIL import Image  # noqa: E402
from pywinauto import Application  # noqa: E402
from test_app import Failed, check, until  # noqa: E402

from cleanframe.media import FrameReader, probe  # noqa: E402
from cleanframe.media.color import to_display_rgb  # noqa: E402

FIRST, SECOND, THIRD = (930, 1730, 2910, 1910), (3010, 70, 3590, 190), (150, 110, 1085, 235)  # The three texts, 4K.
SIZE = (3840, 2160)
RESULTS: list[dict] = []
LAST = 99


def step(number: int, what: str, good, **found) -> None:
    RESULTS.append({"step": number, "what": what, "ok": bool(good), **found})
    print(f"STEP {number}/34 {what}\n" + ("  ok    " if good else "  WRONG ") + json.dumps(found, default=str),
          flush=True)
    if not good:
        raise Failed(f"Step {number} does not hold: {what}")
    if number == LAST:
        raise Failed("This was the last one asked for")


class Studio(t.PlainStart):
    """The new window."""

    def __init__(self, world, app, *args, process: psutil.Process | None = None) -> None:
        if process is None:
            super().__init__(world, app, *args, home=world.home)
        else:  # The one that the other window started.
            self.home, self.process = world.home, Other(process)
            self.app = Application(backend="uia").connect(process=process.pid, timeout=60)
            self.top = self.app.window(**self.TOP)
            until(lambda: self.top.exists() and self.top.is_visible(), 60, "the window")
        self.handle = self.top.wrapper_object().handle
        if type(self) is Studio:
            win32gui.MoveWindow(self.handle, 0, 0, 1920, 1080, True)
            until(lambda: self.have("search"), 30, "the controls")
            time.sleep(1)

    # -- finding and pressing
    def have(self, name: str):
        """The control with this name in the code. Unlike what is shown, it does not change."""
        try:
            return next((c for c in self.controls() if c.element_info.automation_id.endswith("." + name)), None)
        except Exception:  # The window changed while it was read.
            return None

    def get(self, name: str, seconds: float = 20):
        return until(lambda: self.have(name), seconds, f"“{name}”")

    def hit(self, name: str, seconds: float = 20, share: float = 0.5) -> None:
        control = self.get(name, seconds)
        until(control.is_enabled, seconds, f"“{name}” to be possible")
        r = control.rectangle()
        self.mouse([(int(r.left + (r.right - r.left) * share), (r.top + r.bottom) // 2)])

    def type(self, text: str, enter: bool = True) -> None:
        for letter in text:
            win32gui.PostMessage(self.handle, win32con.WM_CHAR, ord(letter), 0)
        time.sleep(0.2)
        if enter:
            self.key(win32con.VK_RETURN)

    def pick(self, box: str, start: str) -> str:
        """Choose from a list what starts like this."""
        self.hit(box)
        time.sleep(0.4)
        name = until(lambda: next((n for n in self.names("MenuItem") if n.startswith(start)), None), 10, f"“{start}”")
        self.press(name)
        time.sleep(0.3)
        return name

    def dialog(self, title: str):
        """Another window of the app, such as the one for exports."""
        found = []

        def look(handle, _x):
            if win32gui.IsWindowVisible(handle) and win32gui.GetWindowText(handle) == title and \
                    win32process.GetWindowThreadProcessId(handle)[1] == self.process.pid:
                found.append(handle)

        until(lambda: win32gui.EnumWindows(look, None) or found, 20, f"the window “{title}”")
        time.sleep(0.5)
        return self.app.window(handle=found[0]).wrapper_object()

    def key(self, code: int, *, down: bool = True, up: bool = True) -> None:
        scan = win32api.MapVirtualKey(code, 0) << 16 | 1
        if down:
            win32gui.PostMessage(self.handle, win32con.WM_KEYDOWN, code, scan)
        if up:
            win32gui.PostMessage(self.handle, win32con.WM_KEYUP, code, scan | 0xC0000000 - (1 << 32))
        time.sleep(0.2)

    def enter(self, name: str, value) -> None:
        self.hit(name)
        self.type(str(value))
        time.sleep(0.3)

    def value(self, name: str) -> str:
        return self.get(name).iface_value.CurrentValue

    def do(self, title: str) -> None:
        """A command, by typing its name into the search."""
        self.hit("search")
        time.sleep(0.4)
        self.type(title, enter=False)
        until(lambda: title in self.names("ListItem"), 10, f"“{title}” in the search")
        self.key(win32con.VK_RETURN)
        time.sleep(0.4)

    def go(self, frame: int) -> None:
        self.enter("Frame number", frame + 1)
        until(lambda: self.value("Frame number") == str(frame + 1), 10, f"frame {frame + 1}")

    def focus(self) -> None:
        """Give the window the keyboard, as Windows does by itself for the owner of a window that closes. On a desktop
        that nobody sees it does not, and then letters go nowhere."""
        user = ctypes.windll.user32
        user.SetFocus.argtypes = user.SetActiveWindow.argtypes = [ctypes.c_void_p]
        me, its = win32api.GetCurrentThreadId(), win32process.GetWindowThreadProcessId(self.handle)[0]
        user.AttachThreadInput(me, its, True)
        user.SetActiveWindow(self.handle)
        user.SetFocus(self.handle)
        user.AttachThreadInput(me, its, False)
        time.sleep(0.2)

    def file(self, path: Path | str) -> None:
        """Answer Windows' own file window."""
        def there():
            found = []
            win32gui.EnumWindows(lambda h, _x: found.append(h) if win32gui.IsWindowVisible(h) and
                                 win32gui.GetClassName(h) == "#32770" and
                                 win32process.GetWindowThreadProcessId(h)[1] == self.process.pid else None, None)
            for dialog in found:
                boxes = []
                with contextlib.suppress(Exception):
                    win32gui.EnumChildWindows(dialog, lambda h, found: found.append(h), boxes)
                for h in boxes:
                    if win32gui.GetClassName(h) == "Edit" and win32gui.GetDlgCtrlID(h) in (1148, 1001, 1152):
                        return dialog, h
            return None

        dialog, box = until(there, 20, "the file window")
        if win32gui.GetWindow(dialog, win32con.GW_OWNER) != self.handle:
            raise Failed("the file window does not belong to the main window, which would not get the keyboard back")
        time.sleep(0.5)
        win32gui.SendMessage(box, win32con.WM_SETTEXT, 0, str(path))
        for _ in range(3):  # A window for folders first goes into the folder, then takes it.
            if win32gui.IsWindow(dialog):
                win32gui.PostMessage(dialog, win32con.WM_COMMAND, 1, 0)
                time.sleep(1)
        until(lambda: not win32gui.IsWindow(dialog), 20, "the file window to close")
        time.sleep(0.5)
        self.focus()

    # -- looking
    def fitted(self):
        r = self.get("picture").rectangle()
        scale = min((r.width() - self.MARGIN) / SIZE[0], (r.height() - self.MARGIN) / SIZE[1])
        return r.left + (r.width() - SIZE[0] * scale) / 2, r.top + (r.height() - SIZE[1] * scale) / 2, scale

    def seen(self, box) -> np.ndarray:
        """What is on the screen at this place of the film."""
        file = self.home / "seen.png"
        self.picture(file)
        left, top, scale = self.fitted()
        inside = win32gui.ClientToScreen(self.handle, (0, 0))
        cut = [int(v) for v in (left - inside[0] + box[0] * scale, top - inside[1] + box[1] * scale,
                                left - inside[0] + box[2] * scale, top - inside[1] + box[3] * scale)]
        out = np.asarray(Image.open(file)).astype(int)[cut[1]:cut[3], cut[0]:cut[2]]
        file.unlink()
        return out

    def white(self, box) -> float:
        return float((self.seen(box).min(-1) > 225).mean())

    def everything(self) -> str:
        try:
            return "\n".join(c.window_text() for c in self.controls())
        except Exception:
            return ""

    def quiet(self, seconds: float) -> None:
        """Until the queue is empty."""
        until(lambda: not waiting(self.home), seconds, "the end of the queue")
        time.sleep(1)


class Other:
    """A process that somebody else started, with what ``Popen`` offers."""

    def __init__(self, process: psutil.Process) -> None:
        self.process, self.pid = process, process.pid

    def poll(self):
        return None if self.process.is_running() and self.process.status() != psutil.STATUS_ZOMBIE else 0

    def wait(self, seconds: float) -> int:
        return self.process.wait(seconds) or 0


class Classic(Studio):
    TOP = {"auto_id": "QApplication.Window"}
    MARGIN = 0


# -- what the app keeps
def runs(home: Path) -> dict[str, tuple[int, int]]:
    return {p.name: (p.stat().st_size, p.stat().st_mtime_ns) for p in (home / "results").rglob("*.run")}


def tasks(home: Path) -> list[dict]:
    out = []
    for file in (home / "queue").glob("*.json"):
        with contextlib.suppress(OSError, ValueError, KeyError):
            out += json.loads(file.read_text("utf-8"))["tasks"]
    return sorted(out, key=lambda x: x["created"])


def waiting(home: Path) -> list[dict]:
    return [x for x in tasks(home) if x["state"] in ("waiting", "running", "paused", "interrupted")]


def saved(project: Path) -> dict:
    with zipfile.ZipFile(project) as z:
        return json.loads(z.read("project.json"))


def beeps_in(file: Path, track: int = 0) -> list[float]:
    """When the beeps of a film are, in seconds from its first picture."""
    import av

    with av.open(str(file)) as c:
        s = c.streams.audio[track]
        rate, blocks, begin = s.rate, [], None
        for f in c.decode(s):
            begin = f.time if begin is None else begin
            blocks.append(f.to_ndarray().reshape(-1, f.samples)[0] if f.format.is_planar else
                          f.to_ndarray().reshape(f.samples, -1)[:, 0])
    ear = Loopback()
    ear.rate, ear.blocks = rate, [(begin, np.concatenate(blocks))]
    _, index = probe(file)
    return [b - index.time(0) for b in ear.beeps(TONE, BEEP, CLICK * 0.4)]


def error_inside(frame, height: int, seconds: float, box) -> float:
    """Mean difference to the same picture without any text, in levels of 255."""
    [clean] = footage.frames(height, np.array([seconds]), text=False)
    x0, y0, x1, y1 = (round(v * height / 2160) for v in box)
    return float(np.abs(to_display_rgb(frame)[y0:y1, x0:x1].astype(int) - clean[y0:y1, x0:x1]).mean())


def repaired(source: Path, result: Path, begin: int, places, boxes) -> dict:
    """Errors in the areas of some frames, before and after. ``begin``: the first frame of the source that is there."""
    (a, ia), (b, ib) = probe(source), probe(result)
    out = {}
    raw, new = FrameReader(a, ia, 4), FrameReader(b, ib, 4)
    for i in places:
        at = ia.time(begin + i)
        out[begin + i] = [[round(error_inside(r.frame(k), a.height, at, box), 1) for box in boxes]
                          for r, k in ((raw, begin + i), (new, i))]
    return out


def gone(errors: dict) -> bool:
    return all(after < before * 0.5 for pair in errors.values() for before, after in zip(*pair, strict=True))


class Run:
    def __init__(self, a) -> None:
        self.app, self.out, self.films = a.app, a.out, a.films
        self.film = a.films / "film.mp4"
        self.project, self.part = a.out / "film.cleanframe", a.out / "part.mp4"
        self.world = t.World(a.out / "world")
        self.home = self.world.home
        check(not self.home.exists(), f"{a.out} is not empty")
        isolated.lend(self.home, a.engine)
        self.world.env.pop("CLEANFRAME_SILENT")  # The sound is real. Notifications are switched off below.
        self.world.env |= isolated.kernels()
        (self.home / "settings.ini").write_text(
            "[setup]\nseen=test\n[updates]\nauto=false\n[quick]\n"
            'notify="\\"off\\""\nclip=10\nvolume=0.15\nstay_awake=false\n', "utf-8")
        self.log = {}
        self.fresh = 300  # Around this frame nothing is finished before step 22.

    def shot(self, win: Studio, name: str) -> None:
        win.picture(self.out / f"{name}.png")

    @staticmethod
    def level(win: Studio) -> float:
        return int(re.search(r"\d+", win.get("speaker").window_text())[0]) / 100

    def listen(self, win: Studio, seconds: float) -> list[float]:
        with Loopback() as ear:
            time.sleep(seconds)
            time.sleep(0.1)
        return ear.beeps(TONE, BEEP, max(self.level(win), 0.05) ** 2 * CLICK * 0.08)

    @staticmethod
    def even(beeps: list[float]) -> float:
        """The largest deviation from a beat of one second, in milliseconds."""
        gaps = np.diff(beeps)
        return float(np.abs(gaps - np.round(gaps)).max() * 1000) if len(gaps) else 999.0

    def sync(self, win: Studio, seconds: float) -> dict:
        """Sound against the picture from outside: a square flashes with each beep. Taking a picture of the window takes
        a while, so this is only as exact as the time between two of them."""
        mark, seen = (60, 2058, 102, 2100), []
        with Loopback() as ear:
            end = time.perf_counter() + seconds
            while time.perf_counter() < end:
                a = time.perf_counter()
                seen.append((a, self.quick(win, mark)))
        beeps = ear.beeps(TONE, BEEP, self.level(win) ** 2 * CLICK * 0.08)
        lit = [(p[0], n[0]) for p, n in zip(seen, seen[1:], strict=False) if n[1] and not p[1]]
        found = [round(1000 * (min(beeps, key=lambda b, y=y: abs(b - y)) - y)) for _, y in lit] if beeps else []
        return {"beeps": len(beeps), "flashes": len(lit), "beat_off_ms": round(self.even(beeps), 1),
                "sound_after_picture_ms": found, "picture_every_ms": round(1000 * seconds / max(1, len(seen))),
                "longest_without_a_look_ms": round(1000 * max(b[0] - a[0] for a, b in zip(seen, seen[1:],
                                                                                      strict=False)))}

    def quick(self, win: Studio, box) -> bool:
        if not hasattr(self, "_fit"):
            self._fit = win.fitted()
        left, top, scale = self._fit
        x, y = win32gui.ScreenToClient(win.handle, (int(left + (box[0] + box[2]) / 2 * scale),
                                                    int(top + (box[1] + box[3]) / 2 * scale)))
        return self.camera(win).pixel(x, y) > 200

    def camera(self, win: Studio):
        if getattr(self, "_camera", None) is None or self._camera.handle != win.handle:
            self._camera = Camera(win.handle)
        return self._camera

    # -- the steps
    def first(self) -> None:
        with Studio(self.world, self.app) as win:
            step(1, "the packaged app starts", True, seconds=round(win.seconds, 2))
            step(2, "it opens the new window by itself", win.have("workspace") is not None or
                 win.have("Workspace") is not None, title=win32gui.GetWindowText(win.handle))
            win.press("Open video or project")
            win.file(self.film)
            until(lambda: "film" in win32gui.GetWindowText(win.handle) and win.have("Frame number"), 60, "the film")
            time.sleep(3)
            self.shot(win, "03 open")
            step(3, "the 4K film is open", "3840 × 2160" in win.everything() and "of 480" in win.everything())

            win.hit("play")
            heard = self.sync(win, 6)
            at = win.value("Frame number")
            win.hit("play")
            step(4, "it plays with its sound, in step", heard["beeps"] >= 4 and heard["beat_off_ms"] < 5 and
                 heard["flashes"] >= 4 and all(abs(x) < 80 for x in heard["sound_after_picture_ms"]), **heard, frame=at)

            win.hit("volume", share=0.4)
            level = self.level(win)
            win.go(0)
            win.hit("play")
            on = self.listen(win, 3.5)
            win.hit("speaker")
            time.sleep(0.4)
            off = self.listen(win, 2.5)
            win.hit("speaker")
            time.sleep(0.4)
            again = self.listen(win, 2.5)
            win.hit("play")
            step(5, "volume changes, mute is silent, and sound comes back", 0.17 < level < 0.45 and len(on) >= 2 and
                 not off and len(again) >= 2, volume=level, beeps=[len(on), len(off), len(again)])

            win.go(0)
            before = self.where(win)
            win.hit("sound settings")
            time.sleep(0.5)
            self.shot(win, "06 sound")
            track = win.pick("sound track", "2. ")
            win.key(win32con.VK_ESCAPE)
            after = self.where(win)
            step(6, "the second track is heard instead of the first", abs(before) < 0.1 and abs(after - 0.5) < 0.1,
                 track=track, beeps_away_from_the_flash=[before, after])
            win.hit("sound settings")
            time.sleep(0.5)
            win.pick("sound track", "1. ")
            win.key(win32con.VK_ESCAPE)

            times, places = [], [470, 3, 251, 120, 121, 330, 60, 400]
            for i in places:
                a = time.monotonic()
                win.go(i)
                times.append(round(time.monotonic() - a, 1))
            line = win.get("timeline field").rectangle()
            win.mouse([(line.left + line.width() // 2, line.top + 10)])
            time.sleep(0.5)
            half = int(win.value("Frame number"))
            step(7, "going to places all over the film", abs(half - 240) < 6, frames=places, by_click=half)

            waves = [p.name for p in (self.home / "waveforms").rglob("*.npz")]
            for _ in range(5):
                win.hit("line.in")
            time.sleep(1)
            self.shot(win, "08 waveform, zoomed")
            spot = win32api.MAKELONG(line.left + 400, line.top + 60)
            for _ in range(4):
                win32gui.PostMessage(win.handle, win32con.WM_MOUSEWHEEL, (-120 & 0xFFFF) << 16, spot)
                time.sleep(0.1)
            time.sleep(1)
            self.shot(win, "08 waveform, scrolled")
            a, b = (np.asarray(Image.open(self.out / f"08 waveform, {n}.png")).astype(int)
                    for n in ("zoomed", "scrolled"))
            moved = float(np.abs(a[-200:] - b[-200:]).mean())
            win.hit("line.fit")
            step(8, "the timeline zooms and scrolls with the waveform", len(waves) in (1, 2) and moved > 1,
                 waveforms=len(waves), changed_by_scrolling=round(moved, 1))

            win.go(0)
            win.hit("tool.rect")
            win.drag(FIRST)
            win.pick("Quality", "High quality")
            win.hit("Preset precision")
            time.sleep(0.5)
            found = (win.value("Expansion number"), win.value("Feathering number"))
            self.shot(win, "09 area")
            step(9, "an area with the Precision preset", found == ("1 px", "1 px"), expansion_feathering=found)

            began = time.monotonic()
            win.hit("preview")
            until(lambda: waiting(self.home), 20, "the job")
            time.sleep(25)
            win.hit("queue")
            time.sleep(1)
            self.shot(win, "10 rendering")
            win.hit("queue")
            win.quiet(900)
            [task] = tasks(self.home)
            files = runs(self.home)
            step(10, "a ten-second ProPainter preview is made on the card", task["state"] == "done" and files,
                 seconds=round(time.monotonic() - began), runs=len(files), made=task.get("reply", {}).get("summary"))

            self.stop(win)
            win.go(0)
            until(lambda: win.white(FIRST) < 0.02, 20, "the repaired picture")
            win.hit("play")
            heard = self.sync(win, 6)
            shown = win.white(FIRST)
            step(11, "the preview plays with sound in step", heard["beeps"] >= 4 and heard["beat_off_ms"] < 5 and
                 all(abs(x) < 80 for x in heard["sound_after_picture_ms"]) and shown < 0.02, **heard, white_left=shown)

            self.stop(win)
            win.go(0)
            win.hit("play")
            win.hit("picture")
            with Loopback() as ear:
                time.sleep(1.2)
                one = int(win.value("Frame number"))
                cleaned = win.white(FIRST)
                win.key(0x51, up=False)
                time.sleep(0.4)
                original = win.white(FIRST)
                self.shot(win, "12 original held")
                time.sleep(0.4)
                win.key(0x51, down=False)
                time.sleep(0.4)
                back, two = win.white(FIRST), int(win.value("Frame number"))
                time.sleep(1.2)
            beat = self.even(ear.beeps(TONE, BEEP, self.level(win) ** 2 * CLICK * 0.08))
            step(12, "Q shows the original while it is held", original > 0.05 > max(cleaned, back) * 2,
                 white=[round(v, 3) for v in (cleaned, original, back)])
            step(13, "playback goes on meanwhile, and so does the sound", two > one + 12 and beat < 5,
                 frames=[one, two], beat_off_ms=round(beat, 1))
            self.stop(win)

            for box, quality in ((SECOND, "Steady"), (THIRD, "Balanced")):
                win.hit("area.add")
                win.hit("tool.rect")
                win.drag(box)
                win.hit("These settings are for own")
                win.pick("Quality", quality)
                time.sleep(0.4)
            self.shot(win, "14 three areas")
            step(14, "two more areas with settings of their own", win.have("area 2") is not None)

            win.go(0)
            win.hit("preview")
            until(lambda: len(tasks(self.home)) == 2, 20, "the job")
            win.hit("queue")
            order = []

            def watch() -> bool:
                for text in re.findall(r"Area \d+   ·   \d of \d to make", win.words()):
                    if text not in order:
                        order.append(text)
                        self.shot(win, f"16 rendering {len(order)}")
                return not waiting(self.home)

            until(watch, 900, "both areas")
            win.hit("queue")
            now, task = runs(self.home), tasks(self.home)[-1]
            step(15, "the first area's results are untouched", all(now.get(k) == v for k, v in files.items()) and
                 len(now) > len(files), kept=len(files), now=len(now), made=task.get("reply", {}).get("summary"))
            step(16, "one area after the other, and the window says which", [x.split("·")[1].strip() for x in order] ==
                 ["1 of 2 to make", "2 of 2 to make"], shown=order)
            self.stop(win)

            for frame, name in ((48, "in"), (168, "out")):
                win.go(frame)
                win.hit("marker.add")
                time.sleep(0.6)
                win.type(name)
                time.sleep(0.4)
            win.go(60)
            win.do("Loop range starts here")
            win.go(100)
            win.do("Loop range ends here")
            win.go(100)
            win.do("Export range between the markers here")
            time.sleep(0.5)
            self.shot(win, "19 markers, loop and export range")
            win.hit("save")
            win.file(self.project)
            until(self.project.exists, 20, "the project")
            kept = saved(self.project)
            marks = [(m["frame"], m["name"]) for m in kept["markers"]]
            step(17, "markers are set", marks == [(48, "in"), (168, "out")], markers=marks)
            step(18, "a loop of one's own", kept["loop"] in ([60, 100], [60, 101]), loop=kept["loop"])
            step(19, "the export range is between the two markers", kept["export_range"] in ([48, 168], [48, 169]),
                 range=kept["export_range"])

            self.exports(win)

    def exports(self, win: Studio) -> None:
        kept = saved(self.project)
        a, b = kept["export_range"]
        files = runs(self.home)
        began = time.monotonic()
        self.export(win, self.part, "20 export")
        win.quiet(300)
        step(20, "only the chosen part is exported, from what is there", self.part.exists() and
             runs(self.home) == files, seconds=round(time.monotonic() - began), megabytes=round(
                 self.part.stat().st_size / 1e6, 1))
        self.check_part(self.part, a, b)

        win.go(self.fresh)
        win.pick("More ways to preview", "Length")
        win.press("3 seconds")
        time.sleep(0.4)
        win.hit("preview")
        until(lambda: any(x["state"] == "running" for x in tasks(self.home)), 30, "the job")
        self.export(win, self.out / "again.mkv", "22 export")
        self.export(win, self.out / "third.mp4")
        time.sleep(6)
        win.hit("queue")
        time.sleep(0.6)
        self.shot(win, "22 queue")
        now = [x["state"] for x in waiting(self.home)]
        step(22, "one preview runs and two exports wait", sorted(now) ==
             ["running", "waiting", "waiting"], states=now)
        win.hit("save")
        time.sleep(1)
        step(23, "the project is saved", True, kilobytes=self.project.stat().st_size // 1024)
        self.files = runs(self.home)
        win.close()
        left = waiting(self.home)
        step(24, "it closes with jobs in the queue", len(left) == 3, states=[x["state"] for x in left])

    def second(self) -> None:
        with Studio(self.world, self.app, self.project) as win:
            until(lambda: "film" in win32gui.GetWindowText(win.handle) and win.have("Frame number"), 60, "the film")
            step(25, "it starts again with the project", True, seconds=round(win.seconds, 2))
            self.queue_again(win)
            self.others(win)
            self.before = (runs(self.home), self.project.read_bytes())
            known = {p.pid for p in psutil.process_iter()}
            win.do("Switch to the classic window…")
            win.press("Switch")
            win.process.wait(30)
        with Classic(self.world, self.app, process=self.new(known)) as old:
            old.wait_words("Frame 1 of 480")
            time.sleep(2)
            self.shot(old, "32 classic window")
            names = [n for n in old.names("ListItem") if n]
            step(32, "the classic window opens the project with its results", runs(self.home) == self.before[0] and
                 self.project.read_bytes() == self.before[1], areas=names, words=[
                     w for w in old.words().split("\n") if "clean" in w.lower() or "marker" in w.lower()][:4])
            known = {p.pid for p in psutil.process_iter()}
            old.press("More")
            old.press(self.named(old, "Switch to the new window"))
            old.press("Switch")
            old.process.wait(30)
        with Studio(self.world, self.app, process=self.new(known)) as win:
            until(lambda: "film" in win32gui.GetWindowText(win.handle) and win.have("Frame number"), 60, "the film")
            time.sleep(2)
            self.shot(win, "34 back again")
            step(33, "and back in the new window", win.have("area 2") is not None)
            win.go(60)
            until(lambda: win.white(FIRST) < 0.02, 20, "the repaired picture")
            words = win.everything()
            step(34, "everything is still there", runs(self.home) == self.before[0] and self.project.read_bytes() ==
                 self.before[1] and len(tasks(self.home)) >= 5, results=len(self.before[0]), jobs=len(tasks(self.home)),
                 finished=re.findall(r"[\d,]+ of [\d,]+ frames finished|\d+% \w+ done", words)[:2])
            win.close()

    def queue_again(self, win: Studio) -> None:
        time.sleep(2)
        win.hit("queue")
        time.sleep(0.8)
        self.shot(win, "26 restored")
        words = win.words()
        still = [x["state"] for x in waiting(self.home)]
        step(26, "the queue is back and waits to be started", "3 jobs are left from the last time" in words and
             "running" not in still, states=still)
        before = runs(self.home)
        win.press("Go on")
        win.quiet(900)
        done = {x["title"]: x["state"] for x in tasks(self.home)}
        now = runs(self.home)
        step(27, "the queue goes on to its end", (self.out / "again.mkv").exists() and
             (self.out / "third.mp4").exists() and set(done.values()) == {"done"}, jobs=done)
        step(28, "finished results were used again", all(now.get(k) == v for k, v in
                                                          {**self.files, **before}.items()),
             kept=len(before), new=len(now) - len(before), made=[
                 x.get("reply", {}).get("summary", {}) for x in tasks(self.home)][-3:])
        win.hit("queue")
        self.check_part(self.out / "third.mp4", *saved(self.project)["export_range"], number=None)

    def others(self, win: Studio) -> None:
        win.do("Open video or project…")
        win.file(self.films / "film-1080p.mp4")
        self.answer(win, "Save")  # The new previews are remembered in the project.
        until(lambda: "film-1080p" in win32gui.GetWindowText(win.handle), 60, "the other film")
        time.sleep(1.5)
        win.do("Use areas from another project…")
        win.file(self.project)
        time.sleep(2)
        self.shot(win, "29 areas of another project")
        until(lambda: win.have("area 2"), 20, "the areas")
        time.sleep(1)
        self.shot(win, "29 areas there")
        step(29, "the areas of the project are in another video", True)
        win.do("Open video or project…")
        win.file(self.project)
        self.answer(win, "Don't save")  # The other video.
        until(lambda: "film-1080p" not in win32gui.GetWindowText(win.handle), 60, "the project")
        time.sleep(1)
        win.do("Use these areas for more videos…")
        time.sleep(0.8)
        win.press("Add videos…")
        win.file(" ".join(f'"{self.films / n}"' for n in ("film-1080p.mp4", "film-1440p.mp4")))
        time.sleep(4)
        for n in ("film-1080p.mp4", "film-1440p.mp4"):
            win.press(n)
            time.sleep(2)
        self.shot(win, "30 batch")
        win.hit("batch folder")
        (self.out / "batch").mkdir()
        win.file(self.out / "batch")
        until(lambda: "Add 2 videos to the queue" in win.everything(), 20, "two videos")
        before = len(tasks(self.home))
        win.press("Add 2 videos to the queue")
        until(lambda: len(tasks(self.home)) >= before + 2, 20, "the jobs")
        step(30, "two videos are added to the queue", True)
        win.quiet(900)
        found = {}
        for n in ("film-1080p", "film-1440p"):
            [file] = (self.out / "batch").glob(f"{n}*")
            (_, ia), (b, ib) = probe(self.films / f"{n}.mp4"), probe(file)
            errors = repaired(self.films / f"{n}.mp4", file, 0, (5, 50), (FIRST, SECOND, THIRD))
            found[file.name] = {"frames": [len(ia), len(ib)], "errors": errors, "tracks": len(b.audio),
                                "beeps": [round(x, 3) for x in beeps_in(file)]}
            check(len(ia) == len(ib) and gone(errors) and len(b.audio) == 2 and
                  np.allclose(found[file.name]["beeps"], [1, 2, 3], atol=0.01), f"{found}")
        step(31, "both files are whole, repaired and in step", True, **found)

    # -- parts of steps
    def where(self, win: Studio) -> float:
        """How many seconds the beeps are away from the flashes, which are at the film's whole seconds."""
        win.go(0)
        win.hit("play")
        found = self.sync(win, 4.5)["sound_after_picture_ms"]
        win.hit("play")
        check(len(found) >= 3, "no flashes or nothing heard")
        return round(float(np.median(np.abs(found))) / 1000, 3)

    @staticmethod
    def answer(win: Studio, button: str) -> None:
        """If a question with this answer comes."""
        for _ in range(3):
            time.sleep(0.7)
            if button in win.names("Button"):
                win.press(button)
                return

    @staticmethod
    def stop(win: Studio) -> None:
        if win.get("play").window_text() == "Pause":
            win.hit("play")

    @staticmethod
    def named(win: Studio, start: str) -> str:
        return until(lambda: next((n for n in win.everything().split("\n") if n.startswith(start)), None), 10, start)

    def export(self, win: Studio, target: Path, shot: str = "") -> None:
        before = len(tasks(self.home))
        win.hit("export")
        dialog = win.dialog("Export video")
        if shot:
            win.picture(self.out / f"{shot}.png", dialog)
        box = next(c for c in dialog.descendants(control_type="Edit") if
                   re.search(r"\.(mp4|mkv|mov)$", c.iface_value.CurrentValue))
        box.iface_value.SetValue(str(target))
        time.sleep(0.3)
        go = next(c for c in dialog.descendants(control_type="Button") if c.window_text() == "Export")
        r = go.rectangle()
        win.mouse([((r.left + r.right) // 2, (r.top + r.bottom) // 2)])
        until(lambda: len(tasks(self.home)) > before, 20, "the export")

    def check_part(self, file: Path, a: int, b: int, number: int | None = 21) -> None:
        (_, ia), (info, ib) = probe(self.film), probe(file)
        late = max(abs((ia.time(a + i) - ia.time(a)) - (ib.time(i) - ib.time(0))) for i in range(len(ib)))
        errors = repaired(self.film, file, a, (0, 60, b - a - 1), (FIRST, SECOND, THIRD))
        begin, length = ia.time(a), (b - a) / 24
        inside = lambda found: [s for s in found if 0.01 < s < length - 0.01]  # noqa: E731  Not those cut in half.
        sound = [inside(beeps_in(file, n)) for n in range(len(info.audio))]
        wanted = [inside(np.arange(1, 20) + shift - begin) for shift in (0, 0.5)]
        off = [round(1000 * max(abs(x - y) for x, y in zip(h, w, strict=True)), 2) if len(h) == len(w) else None
               for h, w in zip(sound, wanted, strict=True)]
        good = len(ib) == b - a and late < 0.001 and gone(errors) and all(v is not None and v < 2 for v in off)
        found = {"frames": len(ib), "times_off_ms": round(1000 * late, 3), "errors_before_after": errors,
                 "beeps_off_ms": off}
        if number:
            step(number, "frames, times, repairs and sound of the part are right", good, **found)
        else:
            check(good, f"{file.name}: {found}")

    def new(self, known: set[int]) -> psutil.Process:
        """The app that the one that just closed started."""
        def look():
            return next((p for p in psutil.process_iter(["name", "exe"]) if p.pid not in known and p.info["name"] ==
                         "CleanFrame.exe" and Path(p.info["exe"] or "") == self.app / "CleanFrame.exe"), None)
        return until(look, 30, "the other window")


class Camera:
    """One place of a window, as fast as Windows allows for a window that nobody sees."""

    def __init__(self, handle: int) -> None:
        import win32ui

        self.handle = handle
        _, _, self.w, self.h = win32gui.GetClientRect(handle)
        self.source = win32ui.CreateDCFromHandle(win32gui.GetWindowDC(handle))
        self.memory, self.bitmap = self.source.CreateCompatibleDC(), win32ui.CreateBitmap()
        self.bitmap.CreateCompatibleBitmap(self.source, self.w, self.h)
        self.memory.SelectObject(self.bitmap)

    def pixel(self, x: int, y: int) -> int:
        import ctypes

        ctypes.windll.user32.PrintWindow(self.handle, self.memory.GetSafeHdc(), 3)
        value = self.memory.GetPixel(x, y)
        return min(value & 255, value >> 8 & 255, value >> 16 & 255)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("app", "films", "out"):
        parser.add_argument(f"--{name}", type=lambda p: Path(p).resolve(), required=True)
    parser.add_argument("--until", type=int, default=99, help="stop after this step")
    parser.add_argument("--engine", type=Path, help="a data folder with the AI engine and models, if not the usual one")
    a = parser.parse_args()
    globals()["LAST"] = a.until
    a.out.mkdir(parents=True, exist_ok=True)
    t.Window.pictures = a.out / "failures"
    run = Run(a)
    try:
        run.first()
        run.second()
        print("FINISHED", flush=True)
    finally:
        (a.out / "acceptance.json").write_text(json.dumps(RESULTS, indent=1, default=str), "utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
