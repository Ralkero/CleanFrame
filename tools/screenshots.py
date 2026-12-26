"""Pictures of the new window for the documents and for looking them over, always of the same generated footage.

    python tools/hidden_desktop.py python tools/screenshots.py --project build/accept/acceptance.cleanframe \\
        --results RESULTS --engine local/home --out build/shots [--only NAME …]

The project is the one that ``tools/acceptance.py`` makes: 4K, three areas, made by three AI engines. That run also
takes the pictures of the queue and of a job at work. Each picture is made in the window itself, never put together
afterwards. Results are only read.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ARGS = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
for _name in ("project", "results", "engine", "out"):
    ARGS.add_argument(f"--{_name}", type=lambda p: Path(p).resolve(), required=True)
ARGS.add_argument("--only", nargs="*", default=[])
A = ARGS.parse_args()
WORK = tempfile.TemporaryDirectory(prefix="cleanframe-shots-", ignore_cleanup_errors=True)
sys.path.insert(0, str(Path(__file__).parent))
import isolated  # noqa: E402

isolated.enter(WORK.name, models=A.engine)
os.environ["CLEANFRAME_RESULTS"] = str(A.results)

from PySide6.QtCore import Qt, QTimer  # noqa: E402
from quick_driver import Driver  # noqa: E402

SHOTS = {}


def shot(name: str, size: tuple[int, int] = (1440, 900)):
    def add(work):
        SHOTS[name] = work, size
        return work
    return add


@shot("welcome")
def welcome(d) -> None:
    d.s.recent.note(str(A.project.with_name("The Quiet Hill.mp4")), d.s.info.path)
    d.s.close_file()


@shot("standard")
def standard(d) -> None:
    d.s.play.seek(60)


@shot("4k", (1920, 1080))
def big(d) -> None:
    d.s.play.seek(170)


@shot("precision")
def precision(d) -> None:
    d.s.cmd.run("workspace.precision")
    d.s.edit.preset("precision")
    d.s.play.seek(40)
    d.spin(0.3)
    d.s.view.show_rect(912, 1716, 190, 110)
    d.s.view.compare = "original"
    d.s.edit.select(0)


@shot("effective")
def effective(d) -> None:
    d.s.cmd.run("workspace.precision")
    d.s.show_masks("blend")
    d.s.play.seek(40)
    d.spin(0.3)
    d.s.edit.select(0)
    d.s.view.show_rect(920, 1720, 60, 36)


@shot("magnifier")
def magnifier(d) -> None:
    d.s.play.seek(200)
    d.s.view.compare = "original"
    d.key("Z")
    d.s.lens(4)
    d.move(d.at(1560, 1815))


@shot("areas")
def areas(d) -> None:
    d.s.play.seek(260)
    d.click("area.add")
    d.key("R")
    d.drag([d.at(2480, 500), d.at(3000, 760)])
    d.s.tools.target = "protect"
    d.drag([d.at(2660, 570), d.at(2820, 690)])
    d.s.tools.target = "remove"
    d.click("area.add")
    d.s.tools.tool = "lasso"
    d.drag([d.at(600, 800), d.at(840, 700), d.at(1040, 860), d.at(860, 1040), d.at(620, 980)])
    d.s.play.seek(300)
    d.key("O")
    d.s.play.seek(260)


@shot("timeline")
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


@shot("compact", (1280, 720))
def compact(d) -> None:
    d.s.prefs.set("density", "compact")
    d.s.cmd.run("workspace.minimal")
    d.s.play.seek(60)


@shot("1600x900", (1600, 900))
def middle(d) -> None:
    d.s.play.seek(170)


@shot("2560x1440", (2560, 1440))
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

    work, size = SHOTS[name]
    home = Path(WORK.name) / name  # Each one starts with the usual settings.
    home.mkdir()
    (home / "storage.json").write_text(json.dumps({"components": str(A.engine)}), "utf-8")
    os.environ["CLEANFRAME_HOME"] = str(home)
    # The real folder has the name of whoever makes the pictures in it.
    Recent.folder = staticmethod(lambda path: "C:\\Videos")
    d = Driver(size)
    d.window.setFlags(d.window.flags() | Qt.WindowType.FramelessWindowHint)
    d.window.resize(*size)
    d.window.show()
    try:
        d.open(A.project)
        d.s.prefs.set("autoplay", False)
        d.until(lambda: d.s.engine.hardware.get("gpu"), 60, "the graphics card")
        d.film()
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
