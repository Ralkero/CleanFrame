"""Pictures of the new window for the documents and for looking them over, always of the same generated footage.

    python tools/hidden_desktop.py python tools/screenshots.py --project OUT/work.cleanframe \\
        --results OUT/world/profile/.cleanframe/results --engine local/home --out build/shots [--only NAME …]

The project is the one that ``packaging/acceptance.py`` makes: 4K, three areas, made by three AI engines. That run also
takes the pictures of a job at work. Each picture is made in the window itself, never put together afterwards. Results
are only read. The film gets another sound track, one that looks like speech.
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


def film() -> Path:
    """The project again, with the same pictures and a sound that has something to show."""
    from fractions import Fraction

    import av
    import numpy as np

    from cleanframe.media import probe
    from cleanframe.project import Project

    project = Project.load(A.project)
    video, rate = Path(WORK.name) / "The Quiet Hill.mp4", 48000
    with av.open(project.source["path"]) as a, av.open(str(video), "w") as b:
        old = a.streams.video[0]
        new, sound = b.add_stream_from_template(old), b.add_stream("aac", rate=rate, layout="stereo")
        seconds, r = float(old.duration * old.time_base), np.random.default_rng(4)
        t = np.arange(round(seconds * rate)) / rate
        syllable = np.repeat(r.uniform(0, 1, int(seconds * 5) + 2), rate // 5)[: len(t)]
        sentence = np.interp(t, np.arange(0, seconds + 1), r.choice([0, 0.25, 1, 1, 0.7], int(seconds) + 1))
        x = 0.5 * sentence * syllable * np.abs(np.sin(np.pi * 5 * t)) * r.normal(0, 0.5, len(t))
        x = np.stack([x, 0.8 * x]).astype(np.float32)
        packets = [p for p in a.demux(old) if p.size]
        for p in packets:
            p.stream = new
        for k in range(0, len(t), 1024):
            f = av.AudioFrame.from_ndarray(np.ascontiguousarray(x[:, k:k + 1024]), "fltp", "stereo")
            f.sample_rate, f.pts, f.time_base = rate, k, Fraction(1, rate)
            packets += sound.encode(f)
        packets += sound.encode(None)
        for p in sorted(packets, key=lambda p: float((p.pts if p.dts is None else p.dts) * p.time_base)):
            b.mux(p)
    project.source = probe(video)[0].identity()
    project.save(video.with_suffix(".cleanframe"))
    return video.with_suffix(".cleanframe")


def shot(name: str, size: tuple[int, int] = (1440, 900)):
    def add(work):
        SHOTS[name] = work, size
        return work
    return add


@shot("welcome")
def welcome(d) -> None:
    d.s.recent.note(d.s.info.path, d.s.info.path)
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


@shot("sound")
def sound(d) -> None:
    d.s.cmd.run("workspace.timeline")
    d.s.play.seek(150)
    d.click("sound settings")
    d.spin(0.5)


@shot("waveform")
def waveform(d) -> None:
    d.s.cmd.run("workspace.timeline")
    d.s.prefs.set("wave_height", 90.0)
    d.s.play.seek(150)
    for _ in range(3):
        d.s.cmd.run("line.in")
    d.spin(0.5)


@shot("range")
def part(d) -> None:
    d.s.cmd.run("workspace.timeline")
    d.s.play.seek(96)
    d.key("Alt+[")
    d.s.play.seek(287)
    d.key("Alt+]")
    d.s.play.seek(190)


@shot("queue")
def queue(d) -> None:
    from cleanframe.desk.queue import HELD
    from cleanframe.project import ExportSettings

    q = d.s.work.queue
    q.hold_all() if hasattr(q, "hold_all") else None
    start = q.engine.ask if hasattr(q.engine, "ask") else None
    del start
    for name, settings, span in (("The Quiet Hill - cleaned 00m04s-00m12s.mp4", ExportSettings(), (96, 288)),
                                 ("The Quiet Hill - cleaned.mkv", ExportSettings("libx265", "very_high"), None)):
        d.s.work.export(str(Path(WORK.name) / name), settings, True, span)
    for task in q.tasks:
        task.state, task.hold = "waiting", HELD
    d.s.cmd.run("queue")
    d.spin(0.8)


@shot("batch", (1600, 900))
def batch(d) -> None:
    import shutil

    from cleanframe.desk import targets
    from cleanframe.media.writer import ENCODERS

    targets.place_trouble = lambda *_a, **_k: ""  # The folder in the picture does not exist here.
    films = []
    for n in (5, 6, 7):
        films.append(Path(WORK.name) / f"The Quiet Hill, episode {n}.mp4")
        if not films[-1].exists():
            shutil.copy(FILM.with_suffix(".mp4"), films[-1])
    d.s.encoders = [e.id for e in ENCODERS]
    d.s.cmd.run("batch")
    b = d.s.batch_
    b.add([str(f) for f in films])
    d.until(lambda: all(e.info or e.error for e in b.entries) and b.picture is not None, 60, "the videos")
    b.choose("folder", "C:\\Videos\\Clean")
    b.select(1)
    d.spin(1.0)


@shot("keys")
def keys(d) -> None:
    d.key("F1")
    d.click("Change keys…")
    d.spin(0.3)


@shot("info")
def info(d) -> None:
    d.key("Alt+Return")
    d.spin(0.3)


@shot("overview")
def overview(d) -> None:
    d.s.cmd.run("workspace.timeline")
    d.s.play.seek(230)
    for _ in range(4):
        d.s.cmd.run("line.in")
    d.spin(0.5)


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
        d.open(FILM)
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
    failed, FILM = 0, film()
    for each in A.only or SHOTS:
        try:
            take(each)
        except Exception as e:  # The others are still wanted.
            failed += 1
            print(f"{each:12} FAILED {type(e).__name__}: {e}", flush=True)
    sys.stdout.flush()
    os._exit(1 if failed else 0)
