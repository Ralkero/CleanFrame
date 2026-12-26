"""Drives the Qt Quick prototype with real input events, for tests and pictures.

    python tools/hidden_desktop.py <python> experiments/frontend/tools/quick.py OUT [--ai | --pictures | --sizes]
"""

import ctypes
import faulthandler
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BUILD = ROOT / "build" / "p14"
sys.path.insert(0, str(ROOT / "tools"))
import isolated  # noqa: E402



def isolate(out: Path) -> None:
    for name in ("results", "temp"):
        shutil.rmtree(out / name, ignore_errors=True)
        (out / name).mkdir(parents=True)
    os.environ["QT_D3D_NO_VBLANK_THREAD"] = "1"  # An invisible desktop has no screen refresh to wait for.
    isolated.enter(ROOT / "local" / "home")
    os.environ.update(CLEANFRAME_RESULTS=str(out / "results"),
                      CLEANFRAME_TEMP=str(out / "temp"), PYTHONUTF8="1")


class Driver:
    def __init__(self, out: Path, ai: bool = False, size=(1440, 900)) -> None:
        sys.path.insert(0, str(ROOT / "experiments" / "frontend" / "quick"))
        import main
        from PySide6.QtCore import QObject, QPoint, QPointF, Qt
        from PySide6.QtTest import QTest

        self.out, self.QObject, self.QPoint, self.QPointF, self.Qt, self.QTest = out, QObject, QPoint, QPointF, Qt, QTest
        self.app, self.studio, self.engine, self.window = main.build(ai)
        self.window.resize(*size)
        self.bad = 0
        self.spin(seconds=0.3)

    def spin(self, done=lambda: False, seconds=0.2) -> bool:
        end = time.perf_counter() + seconds
        while not done() and time.perf_counter() < end:
            self.app.processEvents()
            time.sleep(0.0005)
        return done()

    def item(self, name: str):
        def walk(i):
            if i.objectName() == name:
                return i
            return next((x for c in i.childItems() if (x := walk(c))), None)

        found = walk(self.window.contentItem())
        assert found, f"nothing is called {name}"
        return found

    def at(self, name: str, x=0.5, y=0.5):
        i = self.item(name)
        return i.mapToScene(self.QPointF(i.width() * x, i.height() * y)).toPoint()

    def video(self, x: float, y: float):
        v = self.item("viewport")
        z, c = v.property("zoom"), v.property("center")
        return v.mapToScene(self.QPointF((x - c.x()) * z + v.width() / 2, (y - c.y()) * z + v.height() / 2)).toPoint()

    def drag(self, *points, steps=12, mods=None, button=None) -> None:
        Qt, T = self.Qt, self.QTest
        button, mods = button or Qt.MouseButton.LeftButton, mods or Qt.KeyboardModifier.NoModifier
        T.mouseMove(self.window, points[0])
        self.spin(seconds=0.03)
        T.mousePress(self.window, button, mods, points[0])
        for a, b in zip(points, points[1:]):
            for n in range(1, steps + 1):
                T.mouseMove(self.window, a + (b - a) * n / steps)
                self.spin(seconds=0.004)
        T.mouseRelease(self.window, button, mods, points[-1])
        self.spin(seconds=0.08)

    def key(self, k, mods=None) -> None:
        self.QTest.keyClick(self.window, k, mods or self.Qt.KeyboardModifier.NoModifier)
        self.spin(seconds=0.08)

    def shot(self, name: str) -> None:
        self.spin(seconds=0.25)
        # Through QML, as the picture then has the same size on every display scale.
        path = self.out / f"{name}.png"
        path.unlink(missing_ok=True)
        self.studio.pictureWanted.emit(str(path))
        done = [self.spin(path.exists, 5)]
        if not done or not done[0]:
            print("WRONG no picture", name, flush=True)
            self.bad += 1

    def check(self, what: str, fine: bool, got="") -> None:
        print("ok   " if fine else "WRONG", what, got, flush=True)
        self.bad += not fine

    def shown(self, i: int, seconds=5) -> bool:
        return self.spin(lambda: self.studio.shown is not None and self.studio.shown.index == i, seconds)


def test(out: Path, ai: bool) -> int:
    d = Driver(out, ai)
    s, Qt = d.studio, d.Qt
    d.shot("welcome")
    s.open(str(BUILD / "media" / "1080p24.mp4"))
    d.check("opens and shows the first frame", d.shown(0))
    s.seek(125)
    d.check("seeks", d.shown(125))
    d.drag(d.video(300, 900), d.video(900, 900))
    painted = s.marks.counts[0]
    d.check("brush paints", 17000 < painted < 19500, painted)
    d.key(Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    d.check("undo", s.marks.counts[0] == 0)
    d.key(Qt.Key.Key_R)
    d.drag(d.video(470, 870), d.video(1450, 950))
    d.check("rectangle", 77000 < s.marks.counts[0] < 82000, s.marks.counts[0])
    d.key(Qt.Key.Key_N, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
    d.drag(d.video(1510, 40), d.video(1790, 90))
    d.check("second area", len(s.document.layers) == 2)
    s.setRange(1, 100, 330, True)
    s.rename(1, "Studio credit")
    d.spin(seconds=0.2)
    d.drag(d.at("bar 2", 0.999), d.at("timeline", 0.8, 0.8))
    d.check("dragging the end of a range", 370 < s.document.layers[1].stop < 400, s.document.layers[1].stop)
    d.drag(d.at("bar 2", 0.5), d.at("bar 2", 0.4))
    d.check("moving a range", s.document.layers[1].start < 90, (s.document.layers[1].start, s.document.layers[1].stop))
    d.drag(d.at("timeline", 0.25, 0.05), d.at("timeline", 0.5, 0.05))
    d.check("scrubbing", s.position in (239, 240, 241) and d.shown(s.position), s.position)
    d.spin(seconds=1.5)
    d.shot("areas")
    d.key(Qt.Key.Key_Space)
    d.spin(seconds=2)
    d.check("plays", s._playing and s.position > 270, (s.position, "late", s.player.dropped))
    d.key(Qt.Key.Key_Space)
    v = d.item("viewport")
    v.setProperty("zoomTo", 6.0)
    v.setProperty("center", d.QPointF(1650, 65))
    s.seek(125)
    d.shown(125)
    d.QTest.mouseMove(d.window, d.video(1640, 70))
    d.shot("zoomed")
    v.setProperty("magnifier", True)
    d.item("viewport").metaObject().invokeMethod(v, "fitAll")
    d.spin(seconds=0.1)
    d.QTest.mouseMove(d.window, d.video(1640, 70))
    d.shot("magnifier")
    v.setProperty("magnifier", False)
    line = d.item("line")
    line.setProperty("pps", 1500.0)
    line.setProperty("begin", 5.0)
    d.spin(seconds=1.2)
    d.shot("timeline zoomed")
    if ai:
        d.check("the AI engine answers", d.spin(lambda: bool(s.hardware), 60), s.hardware.get("gpu"))
        s.choose(0)
        for name, value in (("backend", "opencv"), ("expand", 1), ("feather", 1)):
            s.setValue(name, value)
        s.setOwn(False)
        d.spin(seconds=0.6)
        d.key(Qt.Key.Key_P)
        d.check("a job runs", d.spin(lambda: bool(s.job), 3))
        d.check("and finishes", d.spin(lambda: not s.job, 90))
        d.check("its result is shown", d.spin(lambda: s.shown.repaired, 5), s.shown.done)
        d.shot("cleaned")
        d.key(Qt.Key.Key_C, Qt.KeyboardModifier.ShiftModifier)
        d.shot("split")
        s.save(str(out / "test.cleanframe"))
        s.open(str(out / "test.cleanframe"))
        d.check("the saved project opens with its results", d.spin(lambda: s.found.overall is not None and (s.found.overall == 3).any(), 5))
        s.export(str(out / "cleaned.mp4"))
        d.check("an export runs", d.spin(lambda: bool(s.job), 3))
        d.check("and writes a whole video", d.spin(lambda: not s.job, 90) and frames(out / "cleaned.mp4") == 480)
    s.close()
    print("problems:", d.bad)
    return d.bad


def frames(path: Path) -> int:
    from cleanframe.media import probe

    return len(probe(path)[1]) if path.exists() else 0


def scene(d) -> None:
    """The same three areas as in scripts/pictures.json."""
    s = d.studio
    s.open(str(BUILD / "media" / "1080p24.mp4"))
    d.shown(0)
    s.seek(150)
    d.shown(150)
    d.key(d.Qt.Key.Key_R)
    d.drag(d.video(470, 870), d.video(1450, 950))
    s.rename(0, "Release name")
    for name, value in (("backend", "propainter"), ("expand", 1), ("feather", 1)):
        s.setValue(name, value)
    s.areaAction("add")
    d.drag(d.video(1510, 40), d.video(1790, 90))
    s.rename(1, "Studio credit")
    s.setRange(1, 100, 330, True)


def last_area(d) -> None:
    d.studio.areaAction("add")
    d.drag(d.video(70, 55), d.video(560, 115))
    d.studio.rename(2, "Episode title")
    d.studio.setRange(2, 60, 200, True)


def pictures(out: Path) -> int:
    d = Driver(out, True)
    s, v = d.studio, d.item("viewport")
    scene(d)
    d.check("the AI engine answers", d.spin(lambda: bool(s.hardware), 60))
    d.spin(seconds=0.6)
    s.preview(5.0)
    d.check("ProPainter works", d.spin(lambda: s.job and s.job["fraction"] > 0.5, 200))
    d.shot("processing")
    d.check("and finishes", d.spin(lambda: not s.job, 280))
    d.check("its result is shown", d.spin(lambda: bool(s.shown.repaired), 5))
    last_area(d)
    s.seek(250)
    d.shown(250)
    d.spin(seconds=5)  # The message has to go away.
    d.QTest.mouseMove(d.window, d.at("timeline", 0.36, 0.2))
    d.shot("main")
    s.seek(205)
    d.shown(205)
    v.setProperty("mode", "split")
    d.shot("split")
    v.setProperty("mode", "cleaned")
    s.choose(1)
    s.seek(330)
    d.shown(330)
    v.setProperty("insist", True)
    v.setProperty("tool", "brush")
    v.setProperty("brush", 12.0)
    v.setProperty("zoomTo", 6.0)
    v.setProperty("center", d.QPointF(1650, 65))
    d.QTest.mouseMove(d.window, d.video(1640, 80))
    d.shot("precision")
    print("problems:", d.bad)
    return d.bad


def sizes(out: Path) -> int:
    """At one scale, which Qt reads when it starts: QT_SCALE_FACTOR."""
    k = float(os.environ.get("QT_SCALE_FACTOR", 1))
    d = Driver(out)
    d.window.setFlag(d.Qt.WindowType.FramelessWindowHint, True)  # Or it could not be larger than the desktop.
    scene(d)
    last_area(d)
    for w, h in ((1280, 720), (1366, 768), (1600, 900), (1920, 1080), (2560, 1440), (3840, 2160)):
        if w / k < 960 or h / k < 600:
            continue
        d.window.resize(round(w / k), round(h / k))
        d.spin(seconds=0.8)
        v = d.item("viewport")
        real = round(d.window.width() * d.window.devicePixelRatio()), round(d.window.height() * d.window.devicePixelRatio())
        d.check(f"{w} x {h} at {k:.0%}", abs(real[0] - w) < 3, (real, "picture", round(100 * v.width() * v.height() / d.window.width() / d.window.height(), 1), "%"))
        d.shot(f"{w}x{h} at {round(100 * k)}")
    print("problems:", d.bad)
    return d.bad


if __name__ == "__main__":
    faulthandler.enable()
    faulthandler.dump_traceback_later(600 if "--pictures" in sys.argv else 100, exit=True)
    where = Path(sys.argv[1]).resolve()
    where.mkdir(parents=True, exist_ok=True)
    isolate(where)
    # Qt's test functions hold Python's lock while Qt may wait for its render thread, which needs that lock to draw
    # video. Events from a real mouse do not. So here everything runs on one thread; the benchmark uses two.
    os.environ["QSG_RENDER_LOOP"] = "basic"
    code = pictures(where) if "--pictures" in sys.argv else sizes(where) if "--sizes" in sys.argv else test(where, "--ai" in sys.argv)
    sys.stdout.flush()
    # Qt still has threads at work here, and leaving through Python or the C library would pull their memory away.
    # The program itself leaves in the ordinary way, see main.py.
    ctypes.windll.kernel32.TerminateProcess(ctypes.c_void_p(-1), int(bool(code)))
