"""Walks through the existing CleanFrame window with real clicks and keys: counts them, times them, takes pictures.

    python tools/hidden_desktop.py <python> experiments/frontend/tools/audit.py OUT [--no-ai]

Uses generated footage and its own settings and results. Nothing of the user's is read or written.
"""

import json
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BUILD = ROOT / "build" / "p14"
OUT = Path(sys.argv[1]).resolve()
shutil.rmtree(OUT, ignore_errors=True)
(OUT / "home").mkdir(parents=True)
os.environ.update(CLEANFRAME_HOME=str(OUT / "home"), CLEANFRAME_RESULTS=str(OUT / "results"),
                  CLEANFRAME_TEMP=str(OUT / "temp"), CLEANFRAME_CACHE=str(OUT / "none"), PYTHONUTF8="1")
for name in ("models", "gpu-kernels"):  # Large, only read: a link is enough.
    source = ROOT / "local" / "home" / name
    if source.is_dir() and os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(source), str(OUT / "home" / name))

from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from cleanframe.ui import theme, window  # noqa: E402

app = QApplication([])
theme.apply(app)
win = window.Window()
win.resize(1440, 900)
win.show()
report = []
count = {"clicks": 0, "drags": 0, "keys": 0}


def spin(done=lambda: False, seconds=0.3) -> bool:
    end = time.perf_counter() + seconds
    while not done() and time.perf_counter() < end:
        app.processEvents()
        time.sleep(0.001)
    return done()


def shot(name: str, widget=None) -> None:
    spin(seconds=0.15)
    (widget or win).grab().save(str(OUT / f"{name}.png"))


def click(widget) -> None:
    count["clicks"] += 1
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton)
    spin(seconds=0.05)


def key(k, mods=Qt.KeyboardModifier.NoModifier) -> None:
    count["keys"] += 1
    QTest.keyClick(win, k, mods)
    spin(seconds=0.05)


def drag(widget, points: list) -> None:
    count["drags"] += 1
    points = [p.toPoint() if isinstance(p, QPointF) else p for p in points]
    QTest.mousePress(widget, Qt.MouseButton.LeftButton, pos=points[0])
    for a, b in zip(points, points[1:]):
        for n in range(1, 13):
            QTest.mouseMove(widget, a + (b - a) * n / 12)
            spin(seconds=0.004)
    QTest.mouseRelease(widget, Qt.MouseButton.LeftButton, pos=points[-1])
    spin(seconds=0.05)


def picture(*points) -> list:
    return [win.viewport.transform().map(QPointF(*p)) for p in points]


def task(name: str, note: str = "") -> None:
    report.append({"task": name, **count, "note": note})
    print(f"{name}: {count['clicks']} clicks, {count['drags']} drags, {count['keys']} keys. {note}", flush=True)
    count.update(clicks=0, drags=0, keys=0)


ready = []
win.engine.ready.connect(lambda *_: ready.append(1))
shot("01 start")
win.open(str(BUILD / "media" / "1080p24.mp4"))
assert spin(lambda: win.viewport.shown is not None, 20)
shot("02 opened")
count.update(clicks=1)
task("Open a video", "Plus the system's file dialog.")

win.seek(125)
spin(lambda: win.viewport.shown.index == 125, 5)
click(win.tool_buttons["rect"]) if hasattr(win, "tool_buttons") else key(Qt.Key.Key_R)
drag(win.viewport, picture((470, 870), (1450, 950)))
shot("03 painted")
task("Mark a title with a rectangle")
key(Qt.Key.Key_B)
win.viewport.set_zoom(6.0, QPointF(*[v / 2 for v in (win.viewport.width(), win.viewport.height())]))
win.viewport._pan += QPointF(win.viewport.width() / 2, win.viewport.height() / 2) - picture((1650, 65))[0]
win.viewport.update()
win.panel.expand.setValue(8)
win.panel.feather.setValue(6)
drag(win.viewport, picture((1600, 65), (1700, 65)))
shot("04 zoomed, expansion 8 and feather 6 do not show")
key(Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
win.viewport.fit()

click(win.panel.findChildren(type(win.panel.clear))[0]) if False else None
win._area_action("add_layer")
drag(win.viewport, picture((1510, 60), (1790, 60)))
win._set_range(100, 330, record=True)
win.panel.row(1).rename()
win.panel.row(1).edit.setText("Studio credit")
win.panel.row(1)._renamed()
count.update(clicks=1, drags=1, keys=2)
shot("05 two areas")
task("Add a second area with its own times", "I and O at the playhead, or dragging. Only the selected area's range is on the timeline.")

from cleanframe.ui.widgets import Expander  # noqa: E402

for e in win.panel.findChildren(Expander):
    for b in e.findChildren(object):
        if b.metaObject().className() in ("QToolButton", "QPushButton") and b.isCheckable():
            click(b)
            break
shot("06 advanced open")
win.panel.areas.setCurrentRow(0)
spin(seconds=0.2)
task("Reach expansion and feather", "Under “Advanced”, closed by default. On this height the panel has to be scrolled as well.")

if "--no-ai" not in sys.argv:
    print("engine ready:", spin(lambda: bool(ready), 60), flush=True)
    win.panel.preset.setCurrentIndex(win.panel.preset.findData("opencv"))
    win.panel.length.setValue(1.0)
    spin(seconds=0.5)
    key(Qt.Key.Key_P)
    spin(lambda: bool(win.job), 5)
    shot("07 working")
    spin(lambda: not win.job, 60)
    spin(seconds=1.0)
    win._stop_playing()
    spin(seconds=0.5)
    shot("08 preview finished")
    task("Preview a clip")
    key(Qt.Key.Key_C)
    key(Qt.Key.Key_C)
    spin(seconds=0.2)
    shot("09 compare")
    task("Compare with the original", "C goes through three views. There is no view while a key is held.")

for size in ((1280, 720), (1366, 768), (1600, 900), (1920, 1080), (2560, 1440)):
    win.resize(*size)
    spin(seconds=0.3)
    shot("size {}x{}".format(*size))
    got = win.width(), win.height()
    seen = win.panel.areas.visibleRegion().boundingRect().height(), win.panel.preset.visibleRegion().boundingRect().height()
    video = win.viewport.transform().mapRect(win.viewport.rect().__class__(0, 0, 1920, 1080))
    share = video.width() * video.height() / (got[0] * got[1])
    report.append({"size": got, "asked": size, "list visible px": seen[0], "quality visible px": seen[1], "picture share": round(share, 3)})
    print(size, "is", got, "picture takes", f"{share:.0%}", "area list px", seen[0], "quality px", seen[1], flush=True)

names = [w for w in win.findChildren(object) if hasattr(w, "accessibleName") and w.isWidgetType() and w.isVisible()
         and w.metaObject().className() in ("QToolButton", "QPushButton", "QComboBox", "QSlider", "QSpinBox", "QDoubleSpinBox", "QCheckBox", "Button")]
silent = [w.metaObject().className() for w in names if not (w.accessibleName() or getattr(w, "text", lambda: "")())]
print("controls without a name for screen readers:", len(silent), "of", len(names), silent, flush=True)
report.append({"unnamed controls": silent, "controls": len(names)})
(OUT / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
win._dirty = False
win.close()
spin(seconds=0.5)
for name in ("models", "gpu-kernels"):  # The link only, never what it points to.
    if (OUT / "home" / name).exists():
        os.rmdir(OUT / "home" / name)
