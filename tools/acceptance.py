"""The 27 steps of the acceptance workflow, done in the real new window with 4K footage, the AI engine and the card.

    python tools/hidden_desktop.py python tools/acceptance.py edit|reopen|legacy --home HOME --video FILE --out FOLDER

Three programs after each other, because closing and starting again is part of it. The footage is the generated
``4k24.mp4`` of ``experiments/frontend/tools/footage.py``, of which a version without text can be computed, so the
repair is measured and not only looked at. Every step prints what was found; a step that does not hold ends the run.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parents[1]
ARGS = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ARGS.add_argument("part", choices=["edit", "reopen", "legacy"])
for _name in ("home", "video", "out"):
    ARGS.add_argument(f"--{_name}", type=lambda p: Path(p).resolve(), required=True)
ARGS.add_argument("--again", action="store_true", help="the results of an earlier run are there and may be used")
A = ARGS.parse_args()
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "experiments/frontend/tools")]
import isolated  # noqa: E402

isolated.enter(A.home, models=True)
A.out.mkdir(parents=True, exist_ok=True)
PROJECT, EXPORT, NOTES = A.out / "acceptance.cleanframe", A.out / "acceptance.mp4", A.out / "state.json"
FIRST, SECOND = (930, 1730, 2910, 1910), (3010, 70, 3590, 190)  # Around two of the three texts, in video pixels.

import numpy as np  # noqa: E402

RESULTS: list[dict] = []


def step(number: int, what: str, good, **found) -> None:
    RESULTS.append({"step": number, "what": what, "ok": bool(good), **found})
    print(("ok    " if good else "WRONG ") + f"{number:2} {what}  {json.dumps(found, default=str) if found else ''}",
          flush=True)
    if not good:
        raise SystemExit(f"Step {number} does not hold")


def runs() -> dict[str, tuple[int, int]]:
    from cleanframe.pipeline import store

    return {str(p): (p.stat().st_size, p.stat().st_mtime_ns) for p in Path(store.Library().root).rglob("*.run")}


def error_inside(frame, i: int, box) -> float:
    """Mean difference to the same picture without any text, in levels of 255."""
    import footage

    from cleanframe.media.color import to_display_rgb

    [clean] = footage.frames(2160, np.array([i / 24]), text=False)
    x0, y0, x1, y1 = box
    return float(np.abs(to_display_rgb(frame)[y0:y1, x0:x1].astype(int) - clean[y0:y1, x0:x1]).mean())


def ten_seconds(d, began: float) -> None:
    s, q, trace = d.s, d.s.work.queue, []

    def watch() -> dict:
        p, now = s.work.progress, round(time.monotonic() - began, 1)
        if p["on"] and (not trace or now - trace[-1][0] > 2):
            trace.append((now, round(p["overall"], 4), p["left"]))
        return p

    d.until(lambda: watch()["overall"] > 0.3, 900, "progress")
    d.key("Ctrl+J")
    d.spin(0.4)
    d.shot(A.out / "09 working.png")
    d.key("Ctrl+J")
    rows, at = {r["name"]: r["value"] for r in s.work.progress["rows"]}, time.monotonic()
    d.until(lambda: not watch()["on"], 1500, "the preview")
    (A.out / "progress.json").write_text(json.dumps(trace), "utf-8")
    d.until(lambda: s.play.playing, 20, "playing by itself")
    d.key("Space")
    [task] = q.tasks
    step(9, "a ten-second ProPainter preview is made on the graphics card and plays", task.state == "done" and
         task.reply["device"] == "cuda" and task.reply["summary"]["frames_rendered"] >= 240 and
         s.work.preview[1] - s.work.preview[0] in range(230, 251), seconds=round(time.monotonic() - began),
         left_at_30_percent=round(time.monotonic() - at), range=s.work.preview, progress=rows)


def edit() -> None:
    from PySide6.QtCore import Qt
    from quick_driver import Driver

    from cleanframe.masks import refined

    d = Driver((1920, 1080))
    s = d.s
    q = s.work.queue

    def done(seconds: float) -> None:
        d.until(lambda: q.running() is None and not q.waiting(), seconds, "the queue")
        d.settle()
        bad = [t.error for t in q.tasks if t.state == "failed"]
        assert not bad, bad

    def start(name: str):
        """The job that a click adds, or None if everything was there already."""
        before = {t.id for t in q.tasks}
        d.click(name)
        d.until(lambda: {t.id for t in q.tasks} - before or (A.again and "finished already" in s.work.report), 20,
                "the new job")
        return next((t for t in q.tasks if t.id not in before), None)

    d.open(A.video)
    step(1, "4K at 24 frames a second is open", (s.info.width, s.info.height, round(s.info.frame_rate)) ==
         (3840, 2160, 24), frames=len(s.index))
    d.film()
    line = d.find("timeline")
    places = []
    for share in (0.2, 0.8, 0.35):
        d.click(line, line.width() * share, 60)
        d.until(lambda: s.shown.index == s.play.position, 10, "a frame")
        places.append(s.play.position)
    step(2, "clicks on the pictures of the timeline go there", places[1] > places[2] > places[0], frames=places,
         pictures=s.film.count)
    d.wheel(d.place(line, line.width() * 0.35, 60), 6, Qt.KeyboardModifier.ControlModifier)
    d.film()
    d.shot(A.out / "03 time zoom.png")
    step(3, "the timeline is zoomed in", s.line.level > 0.05, level=round(s.line.level, 2))
    s.play.seek(0)
    d.key("Shift+Z")
    d.until(lambda: s.shown.index == 0, 10, "frame 0")
    before = s.view.zoom
    d.wheel(d.at(1920, 1800), 4)
    step(4, "the picture is zoomed in", s.view.zoom > before * 1.5, percent=round(s.view.percent))
    d.key("F")
    d.key("R")
    d.drag([d.at(FIRST[0], FIRST[1]), d.at(FIRST[2], FIRST[3])])
    doc = s.edit.document
    ys, xs = np.nonzero(doc.layer.bitmap)
    step(5, "an area is painted over the text", abs(xs.min() - FIRST[0]) <= 3 and abs(ys.max() - FIRST[3]) <= 3,
         box=[int(v) for v in (xs.min(), ys.min(), xs.max(), ys.max())])
    s.edit.setValue("backend", "propainter")
    d.click("Preset precision")
    now = s.edit.settings()
    step(6, "the Precision preset is chosen", s.edit.preset_name() == "precision", name=s.edit.preset_name())
    step(7, "expansion and feathering are one pixel each", (now.expand, now.feather, now.context, now.window) ==
         (1, 1, 1.0, 0), model=now.backend)
    s.view.masks = "effective"
    d.settle()
    made = refined(doc.layer.bitmap > 127, now.refine)
    seen = s.edit.marks.data[..., 2] > 0
    s.view.show_rect(FIRST[0] - 12, FIRST[1] - 12, 60, 60)
    d.shot(A.out / "08 effective mask.png")
    step(8, "the effective mask is the paint and two pixels more", (seen == made.hole).all() and
         seen.sum() > (doc.layer.bitmap > 0).sum(), pixels=int(seen.sum()))
    s.view.masks = "all"
    d.key("F")
    s.prefs.set("clip", 10.0)
    s.prefs.set("autoplay", True)
    s.play.seek(0)
    began = time.monotonic()
    d.click("preview")
    if A.again:
        d.until(lambda: s.play.playing, 20, "playing what is there")
        d.key("Space")
    else:
        ten_seconds(d, began)
    s.play.seek(100)
    d.until(lambda: s.shown.index == 100 and s.shown.done, 10, "frame 100")
    s.view.compare = "split"
    s.view.show_rect(*FIRST[:2], FIRST[2] - FIRST[0], FIRST[3] - FIRST[1])
    was = (s.view.zoom, s.view.center.x(), s.view.center.y(), s.view.compare, s.view.split, s.play.position)
    d.shot(A.out / "10 compared.png")
    d.key("Q", release=False)
    held = s.view.mode
    d.shot(A.out / "10 original held.png")
    d.let_go("Q")
    step(10, "Q shows the original while it is held, and everything comes back", held == "original" and was == (
        s.view.zoom, s.view.center.x(), s.view.center.y(), s.view.compare, s.view.split, s.play.position))
    d.key("F")
    s.view.compare = "cleaned"
    d.key("Ctrl+M")
    d.spin(0.2)
    d.type("look")
    d.shot(A.out / "11 marker.png")
    d.key("Return")
    step(11, "a marker is set", [(m.frame, m.name) for m in doc.markers] == [(100, "look")], markers=doc.markers,
         shown=s.line.markers, focus=d.window.activeFocusItem().objectName())
    d.key("L")
    step(12, "the first area is locked", doc.layers[0].locked)
    kept = runs()
    d.key("Ctrl+N")
    d.key("R")
    d.drag([d.at(SECOND[0], SECOND[1]), d.at(SECOND[2], SECOND[3])])
    step(13, "a second area is painted elsewhere", len(doc.layers) == 2 and not doc.layers[1].is_empty())
    s.edit.setOwn(True)
    s.edit.setValue("backend", "sttn")
    s.edit.setValue("expand", 4)
    s.edit.setValue("feather", 3)
    d.settle()
    a, b = (doc.settings_of(x) for x in doc.layers)
    step(14, "it has settings of its own", (a.backend, a.expand, b.backend, b.expand) == ("propainter", 1, "sttn", 4))
    s.prefs.set("autoplay", False)
    s.play.seek(0)
    second = start("preview")
    done(900)
    if second or not A.again:
        found = second.reply["summary"]
        step(15, "the second area is made", second.state == "done" and found["frames_rendered"] >= 240,
             took=round(second.worked()), summary=found)
    now = runs()
    step(16, "the first area's results are untouched and were not made again",
         kept and all(now.get(k) == v for k, v in kept.items()) and
         (second is None or second.reply["summary"]["frames_reused"] >= 240), files=len(kept))
    s.play.seek(60)
    d.until(lambda: s.shown.index == 60 and len(s.shown.done) == 2, 10, "both areas")
    found = {}
    from cleanframe.media import FrameReader

    raw = FrameReader(s.info, s.index, 2).frame(60)
    before = [error_inside(raw, 60, box) for box in (FIRST, SECOND)]
    after = [error_inside(s.work.found.compositor.apply(FrameReader(s.info, s.index, 2).frame(60), 60).frame, 60, box)
             for box in (FIRST, SECOND)]
    found = {"error with text": [round(v, 1) for v in before], "repaired": [round(v, 1) for v in after]}
    d.shot(A.out / "17 both areas.png")
    step(17, "both texts are gone in one picture", all(b < a * 0.5 for a, b in zip(before, after, strict=True)),
         **found)
    # More work, and looking around meanwhile.
    s.prefs.set("clip", 2.0)
    d.click("area.add")
    d.key("R")
    d.drag([d.at(150, 110), d.at(1085, 235)])
    s.edit.setOwn(True)
    s.edit.setValue("backend", "lama")
    for place in (48, 144):
        s.play.seek(place)
        start("preview")
    step(18, "two more previews wait in the queue", len([t for t in q.tasks if t.state != "done"]) == 2)
    d.until(lambda: q.running() is not None and s.work.progress["overall"] > 0, 60, "work")
    d.key("Ctrl+J")
    d.shot(A.out / "18 queue.png")
    d.key("Ctrl+J")
    times = []
    while q.running() is not None and len(times) < 25:
        i = 200 + len(times)
        t = time.perf_counter()
        s.play.seek(i)
        d.until(lambda i=i: s.shown.index == i, 10, "a frame")
        times.append(1000 * (time.perf_counter() - t))
        d.spin(0.05)
    step(19, "looking around goes on while it works", len(times) >= 10, frames=len(times),
         median_ms=round(float(np.median(times))), worst_ms=round(max(times)))
    done(600)
    height = s.prefs.get("timeline_height")
    s.cmd.run("workspace.timeline")
    d.spin(0.3)
    d.shot(A.out / "20 timeline workspace.png")
    step(20, "the timeline is larger", s.prefs.get("timeline_height") > height, now=s.prefs.get("timeline_height"))
    s.dialogs.project_name = lambda: str(PROJECT)
    d.key("Ctrl+S")
    d.until(lambda: not s.dirty and PROJECT.exists(), 20, "saving")
    step(21, "the project is saved", True, kilobytes=PROJECT.stat().st_size // 1024)
    NOTES.write_text(json.dumps({
        "runs": runs(), "areas": [[x.id, x.locked, doc.settings_of(x).backend] for x in doc.layers],
        "markers": [m.frame for m in doc.markers], "coverage": s.work.coverage["have"], "previews": s.work.previews,
        "height": s.prefs.get("timeline_height"), "workspace": s.prefs.get("workspace")}), "utf-8")
    assert not d.shell.warnings, d.shell.warnings
    d.close()


def reopen() -> None:
    from PySide6.QtCore import QTimer
    from quick_driver import Driver

    from cleanframe.media import FrameReader, probe

    was = json.loads(NOTES.read_text("utf-8"))
    d = Driver((1920, 1080))
    s = d.s
    listed = [i["path"] for i in s.recent.items]
    step(22, "the program starts again and remembers the project", str(PROJECT) in listed and s.info is None,
         recent=[Path(p).name for p in listed])
    d.open(PROJECT)
    step(23, "the project opens again", s.project_path == PROJECT)
    doc = s.edit.document
    found = {"areas": [[x.id, x.locked, doc.settings_of(x).backend] for x in doc.layers],
             "markers": [m.frame for m in doc.markers], "coverage": s.work.coverage["have"],
             "previews": [list(p) for p in s.work.previews], "height": s.prefs.get("timeline_height"),
             "workspace": s.prefs.get("workspace")}
    step(24, "results, markers, areas, coverage and layout are all there",
         all(found[k] == was[k] for k in found) and {k: list(v) for k, v in runs().items()} == was["runs"], **found)
    s.cmd.run("workspace.standard")
    # The areas end where the ten-second preview ended, so that the export needs little more.
    s.play.seek(239)
    for n, x in enumerate(doc.layers):
        s.edit.select(n)
        if x.locked:
            d.key("L")
        d.key("O")
        assert (x.start, x.stop) == (0, 240), (x.start, x.stop)
    d.settle()
    done_before = s.work.coverage
    q, seen = s.work.queue, {}

    def export(target: Path):
        def answer() -> None:
            dialog = d.app.activeModalWidget()
            if dialog is None or dialog.windowTitle() != "Export video":
                return QTimer.singleShot(200, answer)
            dialog.path.setText(str(target))
            dialog.grab().save(str(A.out / "25 export dialog.png"))
            seen["codec"] = dialog.codec.currentText()
            dialog.go.click()

        target.unlink(missing_ok=True)
        before = {t.id for t in q.tasks}
        QTimer.singleShot(300, answer)
        d.click("export")
        d.until(lambda: {t.id for t in q.tasks} - before, 60, "the export")
        began = time.monotonic()
        d.until(lambda: q.running() is None and not q.waiting(), 1500, "the end of the export")
        [task] = [t for t in q.tasks if t.id not in before]
        return task, round(time.monotonic() - began, 1)

    task, seconds = export(EXPORT)
    files = runs()
    again, alone = export(EXPORT.with_name("again.mp4"))  # Now everything is finished, so this is only exporting.
    step(25, "the video is exported", task.state == again.state == "done" and EXPORT.exists() and runs() == files,
         seconds=seconds, megabytes=EXPORT.stat().st_size >> 20,
         unfinished_before=done_before["need"] - done_before["have"], seconds_when_all_is_finished=alone,
         error=task.error + again.error, **seen)
    (a, ia), (b, ib) = probe(A.video), probe(EXPORT)
    import av

    def sound(path) -> bytes:
        with av.open(str(path)) as c:
            return b"".join(bytes(p) for p in c.demux(audio=0))

    late = max(abs(ia.time(i) - ib.time(i)) for i in range(len(ia)))
    # Every 40th frame, compared with the footage without text. Encoding adds a little to both.
    reader, errors = FrameReader(b, ib, 4), {}
    for i in (0, 60, 100, 160, 239):
        errors[i] = [round(error_inside(reader.frame(i), i, box), 1) for box in (FIRST, SECOND)]
    raw = FrameReader(a, ia, 4)
    with_text = [error_inside(raw.frame(60), 60, box) for box in (FIRST, SECOND)]
    outside = max(error_outside(raw.frame(i), reader.frame(i)) for i in (60, 160))
    gone = all(e < w * 0.5 for v in errors.values() for e, w in zip(v, with_text, strict=True))
    step(26, "times, frames, sound and repairs are right", len(ia) == len(ib) == 480 and late < 0.002 and
         sound(A.video) == sound(EXPORT) and gone and outside < 2.5, frames=len(ib), latest_ms=round(1000 * late, 2),
         error_in_areas=errors, error_with_text=[round(v, 1) for v in with_text], change_elsewhere=round(outside, 2))
    d.key("Ctrl+S")
    d.until(lambda: not s.dirty, 20, "saving")
    d.close()


def error_outside(a, b) -> float:
    """What encoding changed far away from every area."""
    from cleanframe.media.color import to_display_rgb

    part = np.s_[500:1500, 200:3600]
    return float(np.abs(to_display_rgb(a)[part].astype(int) - to_display_rgb(b)[part]).mean())


def legacy() -> None:
    from PySide6.QtWidgets import QApplication

    from cleanframe.project import Project
    from cleanframe.ui import theme
    from cleanframe.ui.window import Window

    app = QApplication([])
    theme.apply(app)
    before = runs()
    win = Window()
    win.resize(1600, 900)
    win.show()
    win.open(str(PROJECT))
    end = time.monotonic() + 60
    while time.monotonic() < end and not (win.document and len(win.document.layers) == 3 and win.viewport.shown):
        app.processEvents()
        time.sleep(0.01)
    end = time.monotonic() + 3
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    win.seek(60)
    end = time.monotonic() + 3
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    win.grab().save(str(A.out / "27 classic window.png"))
    doc, copy = win.document, A.out / "saved by the classic window.cleanframe"
    seen = win.viewport.grab().toImage()
    copy.unlink(missing_ok=True)
    win._project().save(copy)
    old, new = Project.load(PROJECT), Project.load(copy)
    same = [(x.id, x.name, x.start, x.stop, x.locked) for x in old.document.layers] == \
        [(x.id, x.name, x.start, x.stop, x.locked) for x in new.document.layers] and \
        all((x.bitmap == y.bitmap).all() and old.document.settings_of(x) == new.document.settings_of(y)
            for x, y in zip(old.document.layers, new.document.layers, strict=True))
    step(27, "the classic window opens it with everything, and saving there loses nothing", same and
         len(doc.layers) == 3 and old.markers == new.markers and len(new.markers) == 1 and runs() == before and
         not seen.isNull(), areas=[x.name for x in doc.layers], results=len(before), format=old.format(),
         markers=[(m.frame, m.name) for m in new.markers])
    win._dirty = False
    win.close()


def main() -> None:
    try:
        {"edit": edit, "reopen": reopen, "legacy": legacy}[A.part]()
        print("FINISHED", A.part, flush=True)
    finally:
        (A.out / f"{A.part}.json").write_text(json.dumps(RESULTS, indent=1, default=str), "utf-8")


if __name__ == "__main__":
    main()
    sys.stdout.flush()
    os._exit(0)  # Generators and readers of the check itself may still be open.
