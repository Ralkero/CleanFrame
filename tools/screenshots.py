"""Pictures of the new window for the documents and for looking them over, always of the same generated footage.

    python tools/hidden_desktop.py python tools/screenshots.py --media build/p14/media --projects build/p14/bench \\
        --results build/p14/bench/results --engine local/home --out build/shots [--only NAME …]

The projects are the finished ones that ``experiments/frontend/tools/bench.py`` makes with the AI engine. "queue" and
"working" really run the AI. Each picture is made in the window itself, never put together afterwards.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ARGS = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
for _name in ("media", "projects", "results", "engine", "out"):
    ARGS.add_argument(f"--{_name}", type=lambda p: Path(p).resolve(), required=True)
ARGS.add_argument("--only", nargs="*", default=[])
A = ARGS.parse_args()
WORK = tempfile.TemporaryDirectory(prefix="cleanframe-shots-", ignore_cleanup_errors=True)
HOME = Path(WORK.name) / "home"
HOME.mkdir()
(HOME / "storage.json").write_text(json.dumps({"components": str(A.engine)}), "utf-8")
AI = {"queue", "working"}
if not A.only or AI & set(A.only):  # Those make new results, which must not get into the ones of the benchmark.
    shutil.copytree(A.results, HOME / "results")
    os.environ["CLEANFRAME_RESULTS"] = str(HOME / "results")
else:
    os.environ["CLEANFRAME_RESULTS"] = str(A.results)
os.environ["CLEANFRAME_HOME"] = str(HOME)
sys.path.insert(0, str(Path(__file__).parent))

from PySide6.QtCore import Qt, QTimer  # noqa: E402
from quick_driver import Driver  # noqa: E402

SHOTS = {}


def shot(name: str, video: str = "1080p24", size: tuple[int, int] = (1440, 900)):
    def add(work):
        SHOTS[name] = work, video, size
        return work
    return add


@shot("welcome", "")
def welcome(d) -> None:
    pass


@shot("standard")
def standard(d) -> None:
    d.s.play.seek(60)


@shot("4k", "4k24", (1920, 1080))
def big(d) -> None:
    d.s.play.seek(170)


@shot("precision")
def precision(d) -> None:
    d.s.cmd.run("workspace.precision")
    d.s.edit.preset("precision")
    d.s.play.seek(40)
    d.spin(0.3)
    d.s.view.show_rect(500, 858, 210, 130)


@shot("effective")
def effective(d) -> None:
    d.s.cmd.run("workspace.precision")
    d.s.show_masks("blend")
    d.s.play.seek(40)
    d.spin(0.3)
    d.s.view.show_rect(462, 862, 48, 30)


@shot("magnifier")
def magnifier(d) -> None:
    d.s.play.seek(200)
    d.s.view.compare = "original"
    d.key("Z")
    d.s.lens(4)
    d.move(d.at(720, 902))


@shot("areas")
def areas(d) -> None:
    d.s.play.seek(260)
    d.click("area.add")
    d.key("R")
    d.drag([d.at(1240, 200), d.at(1500, 330)])
    d.s.tools.target = "protect"
    d.drag([d.at(1330, 235), d.at(1410, 295)])
    d.s.tools.target = "remove"
    d.click("area.add")
    d.s.tools.tool = "lasso"
    d.drag([d.at(300, 300), d.at(420, 250), d.at(520, 330), d.at(430, 420), d.at(310, 390)])
    d.s.play.seek(300)
    d.key("O")
    d.s.play.seek(260)


@shot("timeline", "4k24")
def timeline(d) -> None:
    d.s.cmd.run("workspace.timeline")
    d.s.play.seek(130)


@shot("frames")
def frames(d) -> None:
    d.s.cmd.run("workspace.timeline")
    d.s.play.seek(118)
    d.s.cmd.run("line.frames")


@shot("markers")
def markers(d) -> None:
    for frame, kind in ((40, "check"), (125, "scene"), (190, "artifact"), (330, "")):
        d.s.play.seek(frame)
        kinds = [k["id"] for k in d.s.line.kinds]
        d.s.line.addMarker(kind if kind in kinds else kinds[0] if kind else "")
    first = d.s.line.markers[2]
    d.s.line.editMarker(first["id"], "Edge flickers", "Look at the lower left corner again", first["kind"], "")
    d.s.play.seek(190)
    d.key("Ctrl+M")
    d.spin(0.3)


@shot("loop")
def loop(d) -> None:
    d.s.play.seek(150)
    d.s.cmd.run("range.start")
    d.s.play.seek(260)
    d.s.cmd.run("range.stop")
    d.s.play.seek(205)
    d.s.play.toggle()
    d.spin(0.6)


@shot("hover")
def hover(d) -> None:
    line = d.find("timeline")
    d.s.play.seek(60)
    d.move(d.place(line, line.width() * 0.62, 60))
    d.spin(1.0)


@shot("settings")
def own_settings(d) -> None:
    d.s.edit.select(1)
    d.s.edit.setOwn(True)
    d.s.edit.setValue("backend", "propainter")
    d.s.edit.setValue("expand", 6)
    d.s.edit.setValue("feather", 5)
    d.click("section advanced")
    d.s.play.seek(60)


@shot("split")
def split(d) -> None:
    d.s.play.seek(60)
    d.s.view.compare = "split"


@shot("side")
def side(d) -> None:
    d.s.play.seek(170)
    d.s.view.compare = "side"


@shot("difference")
def difference(d) -> None:
    d.s.play.seek(60)
    d.s.view.compare = "difference"


@shot("working", "4k24", (1920, 1080))
def working(d) -> None:
    s = d.s
    s.edit.setValue("backend", "propainter")
    s.edit.setValue("expand", 9)
    s.prefs.set("clip", 4.0)
    s.play.seek(0)
    d.click("preview")
    d.until(lambda: s.work.progress["overall"] > 0.25, 300, "progress")
    d.key("Ctrl+J")


@shot("queue")
def queue(d) -> None:
    s = d.s
    s.edit.setValue("backend", "lama")
    s.edit.setValue("expand", 7)
    for frame in (0, 120, 240, 360):
        s.play.seek(frame)
        d.click("preview")
    d.until(lambda: sum(t.state == "done" for t in s.work.queue.tasks) == 1 and s.work.progress["overall"] > 0.1, 300,
            "the second job")
    d.key("Space")
    d.key("Ctrl+J")


@shot("export")
def export(d) -> None:
    done = []

    def look() -> None:
        dialog = d.app.activeModalWidget()
        if dialog is None:
            return QTimer.singleShot(200, look)
        dialog.path.setText("C:\\Videos\\The Quiet Hill - cleaned.mp4")
        d.spin(0.2)
        assert dialog.grab().save(str(A.out / "export.png"))
        done.append(1)
        dialog.reject()

    QTimer.singleShot(400, look)
    d.click("export")
    d.until(lambda: done, 60, "the export window")


@shot("compact", size=(1280, 720))
def compact(d) -> None:
    d.s.prefs.set("density", "compact")
    d.s.cmd.run("workspace.minimal")
    d.s.play.seek(60)


@shot("1600x900", size=(1600, 900))
def middle(d) -> None:
    d.s.play.seek(170)


@shot("2560x1440", "4k24", (2560, 1440))
def large(d) -> None:
    d.s.play.seek(170)


@shot("search")
def search(d) -> None:
    d.key("Ctrl+K")
    d.type("mask")
    d.spin(0.3)


@shot("preferences")
def preferences(d) -> None:
    d.s.cmd.run("settings")
    d.spin(0.3)


def take(name: str) -> None:
    from cleanframe.quick.recent import Recent

    work, video, size = SHOTS[name]
    # The real folder has the name of whoever makes the pictures in it.
    Recent.folder = staticmethod(lambda path: "C:\\Videos")
    d = Driver(size, name in AI)
    d.window.setFlags(d.window.flags() | Qt.WindowType.FramelessWindowHint)
    d.window.resize(*size)
    d.window.show()
    try:
        if not video:
            for kind in ("1080p24", "4k24"):
                d.open(A.projects / f"{kind}-cleaned.cleanframe")
            d.s._dirty = False
            d.s.close_file()
            d.spin(0.3)
        else:
            d.open(A.projects / f"{video}-cleaned.cleanframe")
            d.film()
            d.s.prefs.set("autoplay", False)
        work(d)
        d.spin(0.2)
        d.film()
        d.spin(0.4)
        if name != "export":
            d.shot(A.out / f"{name}.png")
        assert not d.shell.warnings, d.shell.warnings
        print(f"{name:12} {d.window.width()} x {d.window.height()}", flush=True)
    finally:
        d.close()


if __name__ == "__main__":
    A.out.mkdir(parents=True, exist_ok=True)
    failed = 0
    for each in A.only or SHOTS:
        try:
            take(each)
        except Exception as e:  # The others are still wanted.
            failed += 1
            print(f"{each:12} FAILED {type(e).__name__}: {e}", flush=True)
    sys.stdout.flush()
    os._exit(1 if failed else 0)
