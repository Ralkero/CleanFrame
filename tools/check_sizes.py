"""Opens the new window at one Windows scaling and at every screen size, looks for controls that cannot be reached,
paints at each size, and takes a picture.

    python tools/hidden_desktop.py python tools/check_sizes.py SCALE VIDEO OUT      (SCALE like 1.5)

Sizes are those of a screen in real pixels, so at 200 % a 3840 x 2160 screen has room for 1920 x 1080 units.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

SCALE, VIDEO, OUT = float(sys.argv[1]), Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve()
HOME = tempfile.TemporaryDirectory(prefix="cleanframe-sizes-", ignore_cleanup_errors=True)
os.environ.update(CLEANFRAME_HOME=HOME.name, QT_SCALE_FACTOR=str(SCALE))
sys.path.insert(0, str(Path(__file__).parent))

import numpy as np  # noqa: E402
from PySide6.QtCore import QPointF, QRectF, QSize, Qt  # noqa: E402
from quick_driver import Driver  # noqa: E402

SIZES = ((900, 608), (1024, 688), (1280, 720), (1366, 768), (1600, 900), (1920, 1080), (2560, 1440), (3840, 2160))
SMALLEST = (840, 430)  # In units. The window allows less than its usual minimum on screens that are smaller.
NEEDED = ("picture", "play", "time", "preview", "export", "timeline", "tool.brush", "tool.protect", "undo", "queue",
          "main menu")


def controls(d) -> list[tuple[str, QRectF]]:
    out = []
    for item in d.items():
        if item.metaObject().className().startswith(("TextButton", "IconButton", "NumberBox", "Drop", "Check")) and \
                item.width() > 0 and item.opacity() > 0:
            out.append((item.objectName(), item.mapRectToScene(QRectF(0, 0, item.width(), item.height()))))
    return out


def main() -> int:
    d, bad, seen = Driver((1200, 700), False), [], {}
    ratio = d.window.devicePixelRatio()
    # Windows does not let an ordinary window grow beyond the screen it is on.
    d.window.setFlags(d.window.flags() | Qt.WindowType.FramelessWindowHint)
    d.window.setMinimumSize(QSize(*SMALLEST))
    d.window.show()
    d.spin(0.2)
    d.open(VIDEO)
    d.s.edit.document.rectangle(940, 60, 1000, 90)
    d.s.edit.edited()
    for wide, high in SIZES:
        w, h = round(wide / ratio), round((high - 48 * ratio) / ratio)  # Without the task bar.
        if w < SMALLEST[0] or h < SMALLEST[1]:
            seen[f"{wide}x{high}"] = f"smaller than the smallest window ({w} x {h} units)"
            continue
        d.window.resize(w, h)
        d.spin(0.35)
        d.film()
        if (d.window.width(), d.window.height()) != (w, h):
            raise SystemExit(f"The window is {d.window.width()} x {d.window.height()} instead of {w} x {h}")
        where = f"{wide}x{high} at {SCALE:.0%}"
        for tool in d.s.toolList:  # Each can be chosen, and can be seen then.
            d.s.tools.tool = tool
            d.spin(0.02)
            b = d.find(f"tool.{tool}")
            top, rail = b.mapToScene(QPointF(0, 0)).y(), b.parentItem().parentItem().parentItem().parentItem()
            if top < rail.mapToScene(QPointF(0, 0)).y() - 1 or \
                    top + b.height() > rail.mapToScene(QPointF(0, rail.height())).y() + 1:
                bad.append(f"{where}: the tool {tool} is cut off")
        for name in NEEDED:
            if not d.there(name):
                bad.append(f"{where}: {name} is missing")
        inside = QRectF(-0.5, -0.5, d.window.width() + 1, d.window.height() + 1)
        boxes = controls(d)
        for name, box in boxes:
            if not inside.contains(box) and box.y() < d.window.height() and box.x() < d.window.width():
                if name and box.right() > inside.right() + 1:
                    bad.append(f"{where}: {name} leaves the window, {box.getRect()}")
        for n, (name, a) in enumerate(boxes):
            for other, b in boxes[n + 1:]:
                cut = a.intersected(b)
                if cut.width() > 1.5 and cut.height() > 1.5 and not a.contains(b) and not b.contains(a) and \
                        max(a.bottom(), b.bottom()) < d.find("preview").mapRectToScene(QRectF(0, 0, 1, 1)).y() - 12:
                    bad.append(f"{where}: {name} and {other} overlap by {cut.width():.0f} x {cut.height():.0f}")
        # A pixel in the middle and one near a corner, painted with a brush of one pixel.
        doc = d.s.edit.document
        d.s.tools.tool, d.s.tools.size = "brush", 1
        for x, y in ((960, 540), (40, 30), (1880, 1050)):
            before = doc.layer.bitmap.copy()
            d.click(d.at(x + 0.5, y + 0.5))
            changed = np.argwhere(doc.layer.bitmap != before).tolist()
            if changed != [[y, x]]:
                bad.append(f"{where}: a click on {x},{y} painted {changed[:4]}")
            d.key("Ctrl+Z")
        picture = d.find("picture")
        share = picture.width() * picture.height() / (d.window.width() * d.window.height())
        d.shot(OUT / f"{wide}x{high} {round(SCALE * 100)}.png")
        d.key("Tab")
        d.spin(0.3)
        picture = d.find("picture")
        full = picture.width() * picture.height() / (d.window.width() * d.window.height())
        d.key("Escape")
        d.spin(0.2)
        seen[f"{wide}x{high}"] = f"{w} x {h} units, picture {share:.0%} of the window, {full:.0%} without panels"
    print(json.dumps({"scale": SCALE, "ratio": ratio, "seen": seen, "bad": bad, "warnings": d.shell.warnings},
                     indent=1), flush=True)
    d.close()
    return 1 if bad or d.shell.warnings else 0


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(code)
