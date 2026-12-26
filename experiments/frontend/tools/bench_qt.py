"""The measurements of rust/src/bench.rs for the two frontends made with Qt, at the same points.

    python bench_qt.py widgets|quick|new STEPS.json VIDEO [--ai]      (started by bench.py)
"""

import functools
import ctypes
import json
import math
import os
import sys
import time
from collections import deque
from pathlib import Path

which, steps, video = sys.argv[1], json.loads(Path(sys.argv[2]).read_text("utf-8")), sys.argv[3]
AI = "--ai" in sys.argv
if not os.environ.get("CLEANFRAME_KEEP_OUT"):
    sys.exit("Start this through bench.py, which gives it folders of its own. See tools/isolated.py.")
if which != "widgets":
    os.environ.update(QSG_NO_VSYNC="1", QT_D3D_NO_VBLANK_THREAD="1")
if which == "quick":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "quick"))

from PySide6.QtCore import SIGNAL, SLOT, QCoreApplication, QEvent, QObject, QPoint, QPointF, Qt, Signal  # noqa: E402
from PySide6.QtGui import QMouseEvent, QWheelEvent  # noqa: E402

LEFT, NONE = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
CTRL, PLAIN = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.NoModifier
#: What was drawn: (when, frame, state of the masks). Filled where each toolkit is finished with a picture.
drawn: deque = deque(maxlen=20000)


class Sizer(QObject):
    wide, high = Signal(int), Signal(int)


class Widgets:
    """The window of today's CleanFrame."""

    def __init__(self) -> None:
        from PySide6.QtWidgets import QApplication

        from cleanframe.ui import theme, viewport, window

        self.app = QApplication([])
        theme.apply(self.app)
        paint, self.dirty = viewport.Viewport.paintEvent, []

        def painted(v, event):
            paint(v, event)
            self.dirty.append(v.shown.index if v.shown else None)

        viewport.Viewport.paintEvent = painted
        whole = window.Window.event

        def first(w, event):
            done = whole(w, event)
            if event.type() == QEvent.Type.Paint and not drawn:
                drawn.append((time.perf_counter(), None, None))
            return done

        window.Window.event = first
        if not AI:
            window.Engine = Silent
        self.win = window.Window()
        self.view = self.win.viewport
        self.win.resize(1440, 900)
        self.win.show()
        self.win.player.shown.connect(lambda s: setattr(self, "last", s))
        self.last = None

    def after(self) -> None:
        # The window's content reaches the screen when Qt is done with the event, so this is the end of drawing.
        if self.dirty:
            drawn.append((time.perf_counter(), self.dirty[-1], None))
            self.dirty.clear()

    def open(self, path) -> None:
        self.win.open(path)

    def shown(self):
        return self.view.shown.index if self.view.shown else None

    def seek(self, i) -> None:
        self.win.seek(i)

    def play(self, on) -> None:
        if on:
            self.win._play_from(self.win.position)
        elif self.win.playing:
            self.win.toggle_play()

    def dropped(self):
        return None

    def ready(self) -> bool:
        return bool(self.win.engine.hardware)

    def preview(self) -> None:
        self.win.panel.length.setValue(1.0)
        self.win.preview_clip()

    def uploads(self) -> list:
        return []  # The processor makes the picture.

    def cleaned(self):
        return bool(self.last and self.last.cleaned is not None and not self.last.pending)

    def place(self, x, y) -> QPointF:
        return self.view.transform().map(QPointF(x, y))

    def middle(self) -> QPointF:
        return QPointF(self.view.rect().center())

    def mouse(self, kind, p, button, held) -> None:
        w = self.view
        QCoreApplication.postEvent(w, QMouseEvent(kind, p, QPointF(w.mapToGlobal(p)), button, held, PLAIN))

    def wheel(self, p, turns, mods) -> None:
        w = self.view
        QCoreApplication.postEvent(w, QWheelEvent(p, QPointF(w.mapToGlobal(p)), QPoint(), QPoint(0, int(120 * turns)), NONE, mods,
                                                  Qt.ScrollPhase.NoScrollPhase, False))

    def film(self):
        return None  # Its timeline does not zoom or scroll.

    def expand(self, _n):
        return False  # Never shown over the picture.

    def size(self, w, h) -> None:
        self.win.resize(w, h)

    def sized(self, w, h) -> bool:
        return (self.win.width(), self.win.height()) == (w, h)

    def close(self) -> None:
        self.win._dirty = False


    def marks(self):
        return None


class Silent(QObject):
    """In place of the AI engine, so that starting it does not disturb the measurements."""

    ready, broken = Signal(dict), Signal(str)
    hardware = None

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *a, **k: None


class Quick:
    def __init__(self) -> None:
        import main
        import video as v

        render, state = v.Renderer.render, {"at": (None, None)}

        def rendered(r, cb):
            render(r, cb)
            state["at"] = (r.shown.index if r.shown else None, r.mark_uploaded)

        v.Renderer.render = rendered
        self.app, self.s, self.engine, self.win = main.build(AI)
        self.win.frameSwapped.connect(lambda: drawn.append((time.perf_counter(), *state["at"])), Qt.ConnectionType.DirectConnection)
        self.win.requestUpdate()  # The very first picture may have been drawn before anyone listened.
        self.view, self.line = self.find("viewport"), self.find("line")
        self.sizer = Sizer()  # In C++ from end to end: Qt waits for its render thread here, which needs Python's lock.
        QObject.connect(self.sizer, SIGNAL("wide(int)"), self.win, SLOT("setWidth(int)"), Qt.ConnectionType.QueuedConnection)
        QObject.connect(self.sizer, SIGNAL("high(int)"), self.win, SLOT("setHeight(int)"), Qt.ConnectionType.QueuedConnection)

    def find(self, name):
        def walk(i):
            return i if i.objectName() == name else next((x for c in i.childItems() if (x := walk(c))), None)

        return walk(self.win.contentItem())

    def after(self) -> None:
        pass

    def open(self, path) -> None:
        self.s.open(path)

    def shown(self):
        return self.s.shown.index if self.s.shown else None

    def seek(self, i) -> None:
        self.s.seek(i)

    def play(self, on) -> None:
        if on != self.s._playing:
            self.s.togglePlay(1.0, False)

    def dropped(self):
        return self.s.player.dropped

    def ready(self) -> bool:
        return bool(self.s.hardware)

    def preview(self) -> None:
        self.s.preview(1.0)

    def uploads(self) -> list:
        from video import Stats

        return list(Stats.uploads)

    def cleaned(self):
        return bool(self.s.shown and self.s.shown.repaired)

    def place(self, x, y) -> QPointF:
        v = self.view
        z, c = v.property("zoom"), v.property("center")
        return v.mapToScene(QPointF((x - c.x()) * z + v.width() / 2, (y - c.y()) * z + v.height() / 2))

    def middle(self) -> QPointF:
        return self.view.mapToScene(QPointF(self.view.width() / 2, self.view.height() / 2))

    def mouse(self, kind, p, button, held) -> None:
        QCoreApplication.postEvent(self.win, QMouseEvent(kind, p, QPointF(self.win.mapToGlobal(p)), button, held, PLAIN))

    def wheel(self, p, turns, mods) -> None:
        QCoreApplication.postEvent(self.win, QWheelEvent(p, QPointF(self.win.mapToGlobal(p)), QPoint(), QPoint(0, int(120 * turns)),
                                                         NONE, mods, Qt.ScrollPhase.NoScrollPhase, False))

    def film(self):
        return self.line.mapToScene(QPointF(self.line.width() / 2, 50))

    def expand(self, n):
        self.s.setValue("expand", n)
        return True

    def size(self, w, h) -> None:
        self.sizer.wide.emit(w)
        self.sizer.high.emit(h)

    def sized(self, w, h) -> bool:
        return (self.win.width(), self.win.height()) == (w, h)

    def marks(self):
        return self.s.marks.stamp

    def thumbs(self) -> int:
        return self.s.thumbs.made

    def close(self) -> None:
        self.s.close()


class New(Quick):
    """The production window in src/cleanframe/quick."""

    # Searching for them takes a while, so not before the first picture.
    view = functools.cached_property(lambda self: self.find("picture"))
    line = functools.cached_property(lambda self: self.find("timeline"))

    def __init__(self) -> None:
        from cleanframe.quick import app as start, video as v

        start.prepare()
        from PySide6.QtWidgets import QApplication

        from cleanframe.ui import theme

        render, state = v.Renderer.render, {"at": (None, None)}

        def rendered(r, cb):
            render(r, cb)
            state["at"] = (r.item.shown.index if r.item.shown else None, r.marked)

        v.Renderer.render = rendered
        self.app = QApplication([])
        theme.apply(self.app, start.colours())
        self.shell = start.Shell(AI)
        self.s, self.win = self.shell.studio, self.shell.window
        self.win.frameSwapped.connect(lambda: drawn.append((time.perf_counter(), *state["at"])), Qt.ConnectionType.DirectConnection)
        self.win.resize(1440, 900)
        self.win.show()

    def shown(self):
        return self.s.shown.index if self.s.shown else None

    def seek(self, i) -> None:
        self.s.play.seek(i)

    def play(self, on) -> None:
        if on != self.s.play.playing:
            self.s.play.toggle()

    def ready(self) -> bool:
        return bool(self.s.engine.hardware)

    def preview(self) -> None:
        self.s.prefs.set("clip", 1)
        self.s.cmd.run("preview")

    def uploads(self) -> list:
        return []

    def cleaned(self):
        return bool(self.s.shown and self.s.shown.done)

    def place(self, x, y) -> QPointF:
        return self.view.mapToScene(self.s.view.item_at(x, y))

    def expand(self, n):
        self.s.edit.setValue("expand", n)
        return True

    def marks(self):
        return self.s.edit.marks.stamp

    def thumbs(self) -> int:
        return self.s.film.count

    def dropped(self):
        return None  # Counted from the frames that were drawn.

    def size(self, w, h) -> None:
        self.win.resize(w, h)


def spin(done=lambda: False, seconds=10.0) -> bool:
    end = time.perf_counter() + seconds
    while not done():
        if time.perf_counter() > end:
            return False
        ui.app.processEvents()
        ui.after()
        time.sleep(0.0002)
    return True


def until_drawn(since, fits=lambda d: True, seconds=10.0):
    """Milliseconds until a picture that fits was drawn."""
    def found():
        for d in reversed(drawn):
            if d[0] <= since:
                return False
            if fits(d):
                return True
        return False

    if not spin(found, seconds):
        return None
    return 1000 * (next(d[0] for d in drawn if d[0] > since and fits(d)) - since)


def tell(**what) -> None:
    print(json.dumps(what), flush=True)


def measure(v: dict) -> None:
    what, count, ms = v["measure"], v.get("count", 100), []
    if what == "seek":
        for i in v["frames"]:
            t = time.perf_counter()
            ui.seek(i)
            ms.append(until_drawn(t, lambda d, i=i: d[1] == i))
    elif what == "scrub":
        begun, n = time.perf_counter(), 0
        drawn.clear()
        while n < len(v["frames"]):
            now = int((time.perf_counter() - begun) * 60)
            if now >= n and now < len(v["frames"]):
                ui.seek(v["frames"][now])
                n = now + 1
            elif now >= len(v["frames"]):
                break
            spin(lambda: True)
            ui.app.processEvents()
            ui.after()
            time.sleep(0.0002)
        spin(seconds=0.02)
        seen = list(drawn)
        different = sum(a[1] != b[1] for a, b in zip([(0, None), *seen], seen))
        return tell(measure=what, asked=len(v["frames"]), drawn=different, seconds=time.perf_counter() - begun)
    elif what == "job":
        for i in v["frames"]:
            spin(seconds=1.2)  # A finished preview starts to play by itself.
            ui.play(False)
            ui.seek(i)
            spin(seconds=0.7)
            if ui.shown() != i or ui.cleaned():
                print("WRONG: not at an unfinished frame", i, ui.shown(), ui.cleaned(), flush=True)
            t = time.perf_counter()
            ui.preview()
            # Drawings do not say whether they are repaired, so look for the state first, then for the next drawing.
            ms.append(1000 * (time.perf_counter() - t) + until_drawn(time.perf_counter() - 0.001) if spin(ui.cleaned, 30) else None)
    elif what in ("play", "idle"):
        print("PHASE", what, flush=True)
        begun = time.perf_counter()
        drawn.clear()
        if what == "play":
            ui.play(True)
        # As in the real program: Qt sleeps until something happens. A timer ends it.
        from PySide6.QtCore import QEventLoop, QTimer

        loop = QEventLoop()
        QTimer.singleShot(int(v["seconds"] * 1000), loop.quit)
        if which == "widgets":
            keep = ui.dirty
            ui.dirty = Stamps()
            loop.exec()
            ui.dirty = keep
        else:
            loop.exec()
        print("PHASE end", flush=True)
        if what == "idle":
            return tell(measure=what)
        dropped = ui.dropped()
        ui.play(False)
        at, frames = [], []
        for d in list(drawn):
            if d[1] is not None and (not frames or d[1] != frames[-1]):
                at.append(d[0] - begun)
                frames.append(d[1])
        spin(seconds=0.3)
        return tell(measure=what, at=at, frames=frames, dropped=dropped, cleaned=ui.cleaned(), uploads=ui.uploads())
    elif what == "thumbnails":
        if which == "widgets":
            return tell(measure=what, ms=None)
        begun = last = time.perf_counter()
        n = -1
        while time.perf_counter() - last < 0.6:
            spin(seconds=0.002)
            if ui.thumbs() != n:
                n, last = ui.thumbs(), time.perf_counter()
        return tell(measure=what, count=n, ms=[1000 * (last - begun)])
    elif what == "resize":
        for k in range(count):
            w, h = 1100 + (k * 97) % 700, 700 + (k * 61) % 300
            t = time.perf_counter()
            ui.size(w, h)
            if spin(lambda w=w, h=h: ui.sized(w, h), 1):
                ms.append(until_drawn(t))
    elif what == "brush":
        w, h = ui.video
        for k in range(count + 1):
            p = ui.place(w * (0.2 + 0.6 * k / count), h * (0.5 + 0.2 * math.sin(k * 0.35)))
            t = time.perf_counter()
            if k == 0:
                ui.mouse(QEvent.Type.MouseMove, p, NONE, NONE)
                ui.mouse(QEvent.Type.MouseButtonPress, p, LEFT, LEFT)
                spin(seconds=0.1)
                continue
            old = ui.marks()
            ui.mouse(QEvent.Type.MouseMove, p, NONE, LEFT)
            ms.append(until_drawn(t, lambda d, old=old: old is None or d[2] > old))
        ui.mouse(QEvent.Type.MouseButtonRelease, p, LEFT, NONE)
        spin(seconds=0.3)
    elif what in ("zoom", "timeline zoom", "timeline scroll"):
        p = ui.middle() if what == "zoom" else ui.film()
        if p is None:
            return tell(measure=what, ms=None)
        for k in range(count):
            way = 1 if k < count // 2 else -1
            t = time.perf_counter()
            ui.wheel(p, -way if what == "timeline scroll" else way, CTRL if what == "timeline zoom" else PLAIN)
            got = until_drawn(t, seconds=0.25)  # At either end nothing changes, so nothing is drawn.
            if got is not None:
                ms.append(got)
    elif what == "expansion":
        for k in range(count):
            t = time.perf_counter()
            old = ui.marks()
            if not ui.expand(2 if k % 2 == 0 else 12):
                return tell(measure=what, ms=None)
            ms.append(until_drawn(t, lambda d, old=old: d[2] > old))
    tell(measure=what, ms=ms)


class Stamps(list):
    """Notes the time as soon as the picture is painted, as nothing runs after Qt's own event loop turns."""

    def append(self, index) -> None:
        drawn.append((time.perf_counter(), index, None))


ui = {"widgets": Widgets, "quick": Quick, "new": New}[which]()
if not spin(lambda: bool(drawn)):
    sys.exit(f"Nothing was drawn. Visible {ui.win.isVisible()}")
print(f"WINDOW {time.time() - time.perf_counter() + drawn[0][0]:.4f}", flush=True)
ui.open(video)
spin(lambda: any(d[1] is not None for d in drawn), 60)
print(f"PICTURE {time.time() - time.perf_counter() + next(d[0] for d in drawn if d[1] is not None):.4f}", flush=True)
info = ui.win.info if which == "widgets" else ui.s.info
ui.video = info.width, info.height
for step in steps:
    if "measure" in step:
        measure(step)
    elif step.get("wait") == "engine":
        spin(ui.ready, 60)
    elif step.get("wait") not in (None, "shown"):
        spin(seconds=float(step["wait"]) / 1000 if str(step["wait"]).isdigit() else 0.5)
sys.stdout.flush()
ui.close()
# Qt still has threads at work here, and leaving through Python or the C library would pull their memory away.
# The program itself leaves in the ordinary way, see main.py.
ctypes.windll.kernel32.TerminateProcess(ctypes.c_void_p(-1), 0)
