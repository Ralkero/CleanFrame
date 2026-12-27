"""The acceptance walkthrough of phase 1.4D.1: 64 steps in seven stages, in the real windows with the real engine.

    python tools/hidden_desktop.py python tools/walkthrough_d1.py all --out FOLDER [--old SRC] [--older SRC]
                                                                      [--app DIR] [--tests FILE]

``all`` runs the parts below one after the other, each as a program of its own, because closing CleanFrame and starting
it again is part of what is shown. Every video is drawn by ``evaluation/scenarios.py`` or made here; nothing of a
person's is opened. Everything is kept in FOLDER: its own settings, queue, results, the films, pictures of the window,
the reports, and ``walkthrough.md``.

    --old SRC     the ``src`` folder of the audited version (1.4D, 0.4.0-preview.3). It makes a project and finished
                  results, which this version then has to open and use (steps 56 and 57).
    --older SRC   the ``src`` folder of a version before 0.4.0-preview.3, whose results do not say how they were
                  made (step 58). Without it, results of this version with that taken away are used, and said so.
    --app DIR     the packaged preview (the folder with CleanFrameWorker.exe), for steps 61 and 62
    --tests FILE  the output of ``tools/test.py``, for step 64

A step prints ``ok``, ``WRONG`` or ``not performed``. ``all`` ends with 1 if any step is wrong and with 2 if one was not
performed. Nothing is counted as shown because it was skipped. Where a step is shown with the production function
in this process and not through the window, its line says ``how``.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PARTS = ("films", "old", "older", "normal", "unsaved", "restored", "policy", "exports", "publication", "kept",
         "reports", "regression", "compatible", "classic", "packaged", "check")
TOTAL = 64
ARGS = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ARGS.add_argument("part", choices=["all", "summary", "claim", "hold", *PARTS])
ARGS.add_argument("more", nargs="*")
ARGS.add_argument("--out", type=lambda p: Path(p).resolve(), required=True)
ARGS.add_argument("--old", type=lambda p: Path(p).resolve())
ARGS.add_argument("--older", type=lambda p: Path(p).resolve())
ARGS.add_argument("--app", type=lambda p: Path(p).resolve())
ARGS.add_argument("--tests", type=lambda p: Path(p).resolve())
A = ARGS.parse_args()
HELPER = A.part in ("claim", "hold")  # Stand for another program. They touch nothing of CleanFrame's.
if not HELPER:
    sys.path.insert(0, str(ROOT / "tools"))
    import isolated

    # Each demonstration has a data folder of its own, so that the queue of one is not found by the next. Those that
    # belong together share one: before and after closing, and the versions before with this one.
    HOME = A.out / ("home-" + {"restored": "unsaved", "kept": "publication", "old": "before", "older": "before",
                               "compatible": "before", "check": "before"}.get(A.part, A.part))
    if A.part not in ("all", "summary"):
        isolated.enter(HOME, models=True)
FILMS, STATE = A.out / "films", A.out / "steps.json"
N4K, AREAS = 48, ("Logo", "Clock", "Banner")
NOT_PERFORMED = "not performed"
BOX = (40, 150, 280, 200)  # Where the small films are painted.


def step(number: int, what: str, good, **found) -> None:
    """``good`` is true, false, or NOT_PERFORMED with the reason in ``found``."""
    state = NOT_PERFORMED if good == NOT_PERFORMED else "ok" if good else "WRONG"
    found = {("report" if k == "state" else k): v for k, v in found.items()}  # "state" is the step's own.
    steps = json.loads(STATE.read_text("utf-8")) if STATE.exists() else []
    steps = [s for s in steps if s["step"] != number or s["what"] != what]
    steps.append({"step": number, "what": what, "state": state, "part": A.part, **found})
    STATE.write_text(json.dumps(steps, indent=1, default=str), "utf-8")
    print(f"{state:13} {number:2} {what}  {json.dumps(found, default=str) if found else ''}"[:900], flush=True)
    if state == "WRONG":
        raise SystemExit(f"Step {number} does not hold")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_files() -> dict[str, tuple[int, int]]:
    """Every finished result on disk, with its size and when it was last written."""
    root = Path(os.environ["CLEANFRAME_RESULTS"])
    return {str(p.relative_to(root)): (p.stat().st_size, p.stat().st_mtime_ns) for p in root.rglob("*.run")}


def counted(path: Path) -> dict:
    """What a plain decoder gives, asked without anything of CleanFrame: how many pictures, and when each is shown."""
    import av

    with av.open(str(path)) as c:
        v = c.streams.video[0]
        times = [float(f.pts * v.time_base) for f in c.decode(v) if f.pts is not None]
        stored = sum(1 for p in c.demux(v) if p.size) if c.seek(0) is None else 0
    return {"pictures": len(times), "times": times, "in_order": times == sorted(times),
            "each_once": len(set(times)) == len(times), "stored": stored, "size": (v.width, v.height)}


def scene(name: str, frames: int, height: int, width: int):
    from cleanframe.evaluation.scenarios import SCENARIOS

    return SCENARIOS[name](frames, height, width)


def boxes(s) -> list[tuple[int, int, int, int]]:
    """What a person would drag for each area: the rectangle around its paint."""
    import numpy as np

    out = []
    for layer in s.layers:
        ys, xs = np.nonzero(layer.paint)
        out.append((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
    return out


def states(report: dict) -> dict:
    return {c["key"]: c["state"] for c in report["checks"]}


def details(report: dict) -> dict:
    return {c["key"]: c["detail"] for c in report["checks"]}


# -- the films
def spoiled(good: Path, target: Path, places, keep: int = 8) -> Path:
    """The same file with the data of these pictures overwritten, all but their first bytes. Its list of pictures
    stays whole."""
    import av

    with av.open(str(good)) as c:
        packets = sorted((p.pts, p.pos, p.size) for p in c.demux(c.streams.video[0]) if p.size)
    data = bytearray(good.read_bytes())
    for k in places:
        _, pos, size = packets[k]
        data[pos + keep : pos + size] = bytes(size - keep)
    target.write_bytes(data)
    return target


def films() -> None:
    import numpy as np

    from cleanframe.evaluation import synth

    FILMS.mkdir(parents=True, exist_ok=True)
    for name, kind, n, h, w in (("healthy 4K", "several_areas", N4K, 2160, 3840),
                                ("from the version before", "several_areas", 48, 540, 960),
                                # Another length, so that it is another video: results belong to a video
                                # by what is in it, and the two versions' results must not meet.
                                ("from an older version", "several_areas", 40, 540, 960)):
        s = scene(kind, n, h, w)
        synth.write_video(FILMS / f"{name}.mp4", s.source, fps=24, options={"crf": "12", "g": "24"})
        if "version" in name:  # The versions before have no scenes of their own, so they are handed what to paint.
            np.save(FILMS / f"{name} paint.npy", np.stack([x.paint for x in s.layers]))
    for name, n, places in (("small", 60, [23]), ("long", 200, range(23, 200, 20))):
        frames = synth.moving_camera(n, 240, 320, seed=6)
        for k in range(n):  # Every frame is unlike its neighbours, so a repeated one can be told.
            frames[k, 16:48, (k * 5) % 280 : (k * 5) % 280 + 32] = 255
        good = synth.write_video(FILMS / f"healthy {name}.mp4", frames, fps=24, codec="libx265",
                                 options={"crf": "22", "x265-params": "keyint=10:log-level=none"})
        spoiled(good, FILMS / f"damaged {name}.mp4", places)
        if name == "long":  # The same, with its last third whole.
            spoiled(good, FILMS / "damaged in part.mp4", range(23, 140, 20))
    # H.265 passes over such damage without a word. H.264 with nothing left of a picture makes the decoder give up
    # on that piece of the file, which is the other thing a damaged video does.
    frames = synth.moving_camera(60, 240, 320, seed=6)
    good = synth.write_video(FILMS / "healthy h264.mp4", frames, fps=24, options={"crf": "18", "g": "10"})
    spoiled(good, FILMS / "refused small.mp4", [23], keep=0)
    print("films:", *sorted(p.name for p in FILMS.iterdir()), sep="\n  ", flush=True)


# -- the window
class Window:
    def __init__(self) -> None:
        from quick_driver import Driver

        self.d = Driver((1920, 1080))
        self.s, self.q = self.d.s, self.d.s.work.queue
        self.s.prefs.set("autoplay", False)

    def done(self, seconds: float = 900, allow_failed: bool = False) -> None:
        self.d.until(lambda: self.q.running() is None and not self.q.waiting(), seconds, "the queue")
        self.d.settle()
        bad = [t.error for t in self.q.tasks if t.state == "failed"]
        assert allow_failed or not bad, bad

    def job(self, start) -> object:
        """The job that ``start()`` adds, once it has ended."""
        before = {t.id for t in self.q.tasks}
        start()
        try:
            self.d.until(lambda: {t.id for t in self.q.tasks} - before, 30, "the new job")
        except TimeoutError:
            raise TimeoutError(f"no job was added. Said last: {[n['text'] for n in self.s.notices[-3:]]}, "
                               f"{self.s.work.report!r}, held {self.q.held!r}") from None
        self.done(allow_failed=True)
        return next(t for t in self.q.tasks if t.id not in before)

    def paint(self, box, engine: str | None = None, new: bool = False) -> None:
        d = self.d
        if new:
            d.key("Ctrl+N")
        d.key("R")
        d.drag([d.at(box[0], box[1]), d.at(box[2], box[3])])
        if engine:
            self.s.edit.setValue("backend", engine)

    def export(self, target: Path, **more):
        from cleanframe.project import ExportSettings

        return self.job(lambda: self.s.work.export(str(target), ExportSettings(), True, **more))

    def save(self, name: str) -> None:
        """Save the project, as a person does before opening another video."""
        path = A.out / f"{name}.cleanframe"
        self.s.dialogs.project_name = lambda: str(path)
        self.d.key("Ctrl+S")
        self.d.until(lambda: not self.s.dirty and path.exists(), 20, "saving the project")

    def row(self, task) -> dict:
        return next(r for r in self.s.work.tasks if r["id"] == task.id)

    def report(self, task, name: str) -> dict:
        """Open the job's report in the window, keep a picture and both saved forms, and hand back what it says."""
        from cleanframe.desk import report as reporting

        self.s.commands.run(f"queue.report {task.id}")
        self.d.settle()
        self.d.spin(0.4)
        assert self.d.find("report state").property("text") == self.s.work.jobReport["label"], "the report sheet"
        self.d.shot(A.out / f"{name}.png")
        shown = dict(self.s.work.jobReport)
        made = reporting.make(task)
        (A.out / f"{name}.txt").write_text(reporting.text(made), "utf-8")
        (A.out / f"{name}.json").write_text(reporting.as_json(made), "utf-8")
        self.d.key("Escape")
        self.d.spin(0.4)
        assert not self.d.there("report state"), "the report sheet did not close"
        assert shown["state"] == made["state"], (shown["state"], made["state"])
        made["shown_in_the_window"] = shown
        return made

    def close(self) -> None:
        assert isolated.PICTURE.changes() == [], isolated.PICTURE.changes()
        self.d.close()


# -- stage 1: normal processing
def normal() -> None:
    film = FILMS / "healthy 4K.mp4"
    scenario = scene("several_areas", N4K, 2160, 3840)
    w = Window()
    d, s = w.d, w.s
    step(1, "the new CleanFrame window is started, with its engine", d.window.isVisible() and s.info is None,
         version=__import__("cleanframe").__version__)
    d.open(film)
    step(2, "controlled 4K footage is open", (s.info.width, s.info.height, len(s.index)) == (3840, 2160, N4K),
         frames=len(s.index), fps=round(s.info.frame_rate, 3))
    for n, box in enumerate(boxes(scenario)):
        w.paint(box, "propainter" if n == 0 else None, new=n > 0)
    doc = s.edit.document
    apart = all(not (a.bitmap > 0)[b.bitmap > 0].any() for a in doc.layers for b in doc.layers if a is not b)
    step(3, "three areas are painted, apart from each other", len(doc.layers) == 3 and apart and
         all(not x.is_empty() for x in doc.layers), pixels=[int((x.bitmap > 0).sum()) for x in doc.layers])
    d.shot(A.out / "03 three areas.png")
    files_before = run_files()
    first = w.job(lambda: s.work.start("rest"))
    made = first.reply.get("summary", {})
    cards = sorted({v for a in first.reply["diagnostics"]["reconstruction"]["areas"] for v in a["devices"]})
    step(4, "a real AI preview was rendered on the graphics card", first.state == "done" and cards == ["cuda"] and
         made.get("frames_rendered", 0) >= 3 * N4K and len(run_files()) > len(files_before),
         frames_made=made.get("frames_rendered"), devices=cards, gpu=first.reply["diagnostics"].get("hardware"),
         seconds=round(first.worked(), 1), scale=made.get("scale"))
    files = run_files()
    s.work.start("rest")
    d.spin(1.5)
    w.done()
    again = [t for t in w.q.tasks if t.id != first.id]
    step(5, "the finished preview is used again: nothing is made a second time", run_files() == files and
         len(files) > 0 and all(t.reply.get("summary", {}).get("frames_rendered", 0) == 0 for t in again),
         said=s.work.report, files=len(files),
         frames_used_again=[t.reply.get("summary", {}).get("frames_reused") for t in again])
    report = w.report(first, "06 report of the preview")
    area = report["reconstruction"]["areas"][0]
    lowest = min(x["lowest_scale"] for x in report["reconstruction"]["areas"])
    step(6, "its report says what ran, on what, and at what size", states(report)["engine"] ==
         states(report)["device"] == "passed" and area["engines_recorded"] == ["propainter"] and
         lowest == made.get("scale") and (states(report)["scale"] == "passed") == (lowest == 1.0),
         state=report["state"], checks=states(report), model=area["models_recorded"], lowest_size=lowest,
         said=list(report["warnings"]))
    target = A.out / "07 whole.mp4"
    target.unlink(missing_ok=True)
    whole = w.export(target)
    exported = w.report(whole, "07 report of the export")
    record = whole.reply.get("integrity") or {}
    step(7, "a strict export of the whole video is saved, and every check of the file passed", whole.state == "done"
         and target.is_file() and record.get("mode") == "strict" and record.get("missing") == [] and
         all(states(exported)[k] in ("passed", "not applicable") for k in
             ("source", "decoding", "frames", "order", "timing", "pictures", "size", "sound", "subtitles",
              "chapters", "publication")), state=exported["state"], checks=states(exported),
         evidence=record.get("evidence", {}).get("order"), megabytes=target.stat().st_size >> 20)
    theirs, mine = counted(film), counted(target)
    late = max((abs(a - b) for a, b in zip(theirs["times"], mine["times"], strict=False)), default=None)
    step(8, "counted again with a plain decoder: as many pictures as the source, each once, at the same times",
         mine["pictures"] == theirs["pictures"] == N4K == mine["stored"] and mine["in_order"] and mine["each_once"]
         and late is not None and late < 1e-6 and mine["size"] == (3840, 2160), pictures=mine["pictures"],
         stored=mine["stored"], largest_time_difference_ms=None if late is None else round(late * 1000, 6))
    w.close()


# -- stage 2: the queue, while its folder does not take the copies of the project
def is_copy(path: Path) -> bool:
    return ".cleanframe" in path.name or (path.suffix == ".part" and path.name.count(".") >= 2)


def unsaved() -> None:
    from cleanframe.desk.keep import digest
    from cleanframe.project import ExportSettings, Project
    from cleanframe.quick import dialogs

    w = Window()
    d, s = w.d, w.s
    d.open(FILMS / "healthy small.mp4")
    w.paint(BOX, "opencv")
    w.q.held = "Not now."  # So that the jobs wait, as they would behind a long one.
    folder, real = w.q.keep.folder, io.open

    def opening(file, mode="r", *more, **options):
        if not isinstance(file, int) and "w" in mode and Path(file).parent == folder and is_copy(Path(file)):
            raise OSError(28, "No space left on device")
        return real(file, mode, *more, **options)

    io.open = opening  # From here on a job's copy of the project cannot be written. The list of jobs can.
    s.work.start("rest")
    s.work.export(str(A.out / "20 first.mp4"), ExportSettings(), True)
    s.work.export(str(A.out / "20 second.mp4"), ExportSettings(), True, span=(10, 30))
    d.settle()
    waiting = [(t.kind, t.state) for t in w.q.tasks]
    step(9, "three jobs are queued", len(waiting) == 3 and all(state == "waiting" for _, state in waiting),
         jobs=waiting)
    w.q.save()
    d.settle()
    listed = [json.loads(f.read_text("utf-8")) for f in folder.glob("*.json")]
    copies = [p.name for p in folder.iterdir() if is_copy(p)]
    step(10, "the folder takes the list of jobs and not their copies of the project", len(listed) == 1 and
         len(listed[0]["tasks"]) == 3 and copies == [] and all(t.loose for t in w.q.tasks),
         list_on_disk=len(listed[0]["tasks"]) if listed else None, copies_on_disk=copies,
         why=[t.loose for t in w.q.tasks][:1])
    p = dict(s.work.persist)
    s.commands.run("queue")
    d.settle()
    d.shot(A.out / "11 queue not saved.png")
    step(11, "the window says that the work is not saved, and whose", p["state"] == "copies" and p["jobs"] == 3 and
         "would be lost" in p["text"] and d.find("queue unsaved").property("visible") and
         all(r["unsaved"] for r in s.work.tasks), said=p["text"], short=p["short"])
    w.save("12 project")  # So that closing has nothing to ask about the project itself.
    asked = []
    dialogs.Dialogs.queue_unsaved = lambda _s, jobs, why, copies="": asked.append((jobs, why, copies)) or "back"
    closed = s.mayClose()
    step(12, "closing asks first, names the jobs, and 'Go back' keeps the window open", not closed and
         len(asked) == 1 and asked[0][0] == 3 and "No space left" in asked[0][1] and not s._closed and
         d.window.isVisible(), asked=asked[0] if asked else None)
    io.open = real
    step(13, "the folder takes files again", io.open is real)
    s.commands.run("queue.save")
    d.settle()
    p = dict(s.work.persist)
    step(14, "saving again works, and the warning ends", p["text"] == "" and not any(t.loose for t in w.q.tasks) and
         all(not r["unsaved"] for r in s.work.tasks), said=s.notices[-1]["text"])
    on_disk = json.loads(next(folder.glob("*.json")).read_text("utf-8"))["tasks"]
    right = []
    for task, kept in zip(w.q.tasks, on_disk, strict=True):
        copy = folder / kept["snapshot"]["name"]
        data = copy.read_bytes()
        project = Project.load(copy)
        right.append(digest(data) == kept["snapshot"]["sum"] == task.snapshot["sum"] and len(data) ==
                     kept["snapshot"]["size"] and len(project.document.layers) == 1 and
                     not project.document.layers[0].is_empty())
    step(15, "each job's copy of the project is on disk: whole, with the checksum the list names, and loadable",
         right == [True, True, True], copies=[t["snapshot"]["name"] for t in on_disk])
    (A.out / "queue-before.json").write_text(json.dumps(
        {"ids": [t.id for t in w.q.tasks], "sums": [t.snapshot["sum"] for t in w.q.tasks],
         "temporary": str(s.work.folder)}), "utf-8")
    asked.clear()
    closed = s.mayClose()
    step(16, "now the window closes without a question", closed and asked == [] and s._closed)
    w.d.spin(0.3)
    assert isolated.PICTURE.changes() == []
    w.d.close()


def restored() -> None:
    import shutil

    from cleanframe.media import probe

    was = json.loads((A.out / "queue-before.json").read_text("utf-8"))
    temporary = Path(was["temporary"])
    there = temporary.exists()
    if there and temporary.name.startswith("cleanframe-"):  # The closed window's own; it removes it itself.
        shutil.rmtree(temporary, ignore_errors=True)
    step(17, "the closed window's temporary folder is gone", not temporary.exists(),
         removed_here=there, folder=temporary.name)
    w = Window()
    d, s = w.d, w.s
    step(18, "CleanFrame is started again, as a new program", os.getpid() != was.get("pid") and
         Path(s.work.folder) != temporary, process=os.getpid())
    back = [(t.id, t.kind, t.state, t.snapshot.get("sum")) for t in w.q.tasks]
    step(19, "the three jobs are back as they were queued, and nothing started by itself",
         [b[0] for b in back] == was["ids"] and [b[3] for b in back] == was["sums"] and w.q.running() is None and
         not any(t.lost for t in w.q.tasks), jobs=[b[:3] for b in back])
    d.shot(A.out / "19 queue restored.png")
    s.commands.run("queue.continue")
    w.done()
    ended = [(t.kind, t.state) for t in w.q.tasks]
    first, second = A.out / "20 first.mp4", A.out / "20 second.mp4"
    step(20, "'Go on' runs them to the end, and the videos are whole", all(state == "done" for _, state in ended) and
         len(probe(first)[1]) == 60 and len(probe(second)[1]) == 20 and counted(first)["pictures"] == 60,
         jobs=ended)
    w.close()


# -- stage 3: which finished results count
def policy() -> None:
    w = Window()
    d, s = w.d, w.s
    d.open(FILMS / "damaged in part.mp4")
    w.paint(BOX, "sttn")
    # The 24th picture was overwritten; what a decoder loses with it depends on the codec, so the frames around it
    # are tried until one is found that had to be made from another.
    for here in (27, 23, 24, 22, 26, 28, 21):
        s.play.seek(here)
        d.settle()
        quick = w.job(lambda: s.work.start("frame"))
        stood = quick.reply.get("summary", {}).get("stand_ins", [])
        if any(e["requested"] == here for e in stood):
            break
    step(21, "a quick check of a frame that cannot be read is made from a frame beside it", quick.state == "done"
         and any(e["requested"] == here and e["actual"] != here for e in stood),
         pairs=[(e["requested"], e["actual"]) for e in stood][:6], listed_as_made_that_way=len(s.work.found.stood_in))
    files = run_files()
    s.limit("strict_input", True)
    d.settle()
    step(22, "'Only from frames that can be read' is switched on", s.limits.get("strict_input") is True)
    again = w.job(lambda: s.work.start("frame"))
    step(23, "the same frame is asked for again", again.id != quick.id and again.kind == "frame")
    found = s.work.found
    step(24, "the quick check made with a stand-in is refused: the job fails, and it is not shown as a result",
         again.state == "failed" and "cannot be read" in (again.error + again.hint) and
         again.reply.get("summary", {}).get("frames_reused", 0) == 0, said=again.error,
         kept_out=found.kept_out if hasattr(found, "kept_out") else None)
    s.limit("strict_input", False)
    d.settle()
    step(25, "back to the usual way", not s.limits.get("strict_input"))
    whole = w.job(lambda: s.work.start("rest"))
    stood = whole.reply.get("summary", {}).get("stand_ins", [])
    far = max((abs(e["requested"] - e["actual"]) for e in stood), default=0)
    step(26, "the whole video is reconstructed; some frames stood in from more than one frame away",
         whole.state == "done" and far >= 2 and len(stood) > 0, stand_ins=len(stood), farthest=far)
    files = run_files()
    s.limit("stand_in_limit", 1)
    d.settle()
    step(27, "the distance a stand-in may have is lowered to 1", s.limits.get("stand_in_limit") == 1)
    same = w.job(lambda: s.work.start("rest"))
    step(28, "the same is asked for again, without 'render again'", same.id != whole.id and not same.force)
    kept_out = dict(getattr(s.work.found, "kept_out", {}) or {})
    step(29, "the results made from farther away are not used: the job says so and makes nothing from them",
         same.state == "failed" and "within 1 frame" in (same.error + same.hint), said=same.error,
         hint=same.hint[:200], kept_out=str(kept_out)[:300])
    # A stretch that every frame of can be read. Its results were made without a stand-in, so they count as before.
    clear = w.export(A.out / "30 a part that was not affected.mp4", span=(164, 196))
    made = clear.reply.get("summary", {})
    step(30, "results that never had a stand-in are still used: nothing is made again there, no file is touched",
         clear.state == "done" and made.get("frames_rendered", 1) == 0 and made.get("frames_reused", 0) > 0 and
         run_files() == files, frames_used_again=made.get("frames_reused"), files=len(files),
         said=clear.error or s.work.report, pictures=counted(Path(clear.reply["path"]))["pictures"])
    w.close()


# -- stage 4: what makes two exports the same, and what an export says of itself
def exports() -> None:
    from cleanframe.project import ExportSettings

    w = Window()
    d, s = w.d, w.s
    d.open(FILMS / "healthy small.mp4")
    w.paint(BOX, "opencv")
    w.q.held = "Not now."
    out = A.out / "31 same name.mp4"

    def ask(settings=None, **more) -> object:
        before = len(w.q.tasks)
        s.work.export(str(out), settings or ExportSettings(), True, **more)
        d.settle()
        return w.q.tasks[-1] if len(w.q.tasks) > before else None

    first = ask()
    again = ask()
    lenient = ask(recover=True)
    step(31, "the same export twice is one job; with 'leave out what cannot be read' it is asked for once more",
         first is not None and again is None and lenient is not None, jobs=len(w.q.tasks))
    step(32, "they stay two jobs, each with its own setting and its own name", lenient is not first and
         lenient.recover and not first.recover and Path(lenient.target).name == "31 same name (2).mp4" and
         Path(first.target) == out and ask(recover=True) is None, names=[Path(t.target).name for t in w.q.tasks])
    replacing = ask(replace=True)
    step(33, "with leave to replace a file it is a third job, and the leave is not handed to the others",
         replacing is not None and not first.replace and not lenient.replace and
         replacing.asked.get("replace") is True and ask(replace=True) is None,
         jobs=[(Path(t.target).name, t.replace, t.recover) for t in w.q.tasks])
    better = ask(ExportSettings("", "very_high"))
    other = ask(ExportSettings("libx265"))
    step(34, "another quality and another codec are jobs of their own", better is not None and other is not None
         and better.settings["quality"] == "very_high" and other.settings["encoder"] == "libx265" and
         first.settings["quality"] == "high" and len(w.q.tasks) == 5 and
         ask(ExportSettings("libx265")) is None, jobs=len(w.q.tasks))
    for task in list(w.q.tasks):
        w.q.remove(task.id)
    w.q.held = ""
    w.q.release()
    w.save("34 project")
    d.open(FILMS / "damaged small.mp4")
    target = A.out / "35 damaged.mp4"
    target.write_bytes(b"what was here before")
    refused = w.job(lambda: s.work.export(str(target), ExportSettings(), False, replace=True))
    step(35, "damaged footage is exported the strict way", refused.kind == "export" and not refused.recover)
    refusal = w.report(refused, "36 report of the refusal")
    step(36, "it is refused: the frames are named, the checks say what failed, the file that was there is as it was",
         refused.state == "failed" and "could not be read" in refused.error and
         target.read_bytes() == b"what was here before" and refusal["state"] == "failed" and
         states(refusal)["source"] == "failed" and states(refusal)["job"] == "failed" and
         states(refusal)["publication"] == "not performed", said=refused.error, checks=states(refusal))
    s.commands.run(f"queue.recover {refused.id}")  # The button of the message. It is the same job, done again.
    d.until(lambda: refused.state != "failed", 30, "the recovery")
    w.done(allow_failed=True)
    saved = Path(refused.reply.get("path", ""))
    step(37, "asked for, the export leaves out what cannot be read and is saved", refused.state == "done" and
         refused.recover and saved.is_file(), file=saved.name, notes=refused.reply.get("notes"))
    told = w.report(refused, "38 report of the recovery")
    record = refused.reply["integrity"]
    in_json = json.loads((A.out / "38 report of the recovery.json").read_text("utf-8"))
    shown = told["shown_in_the_window"]
    row = w.row(refused)
    step(38, "the engine's record, the window, the list of jobs and the saved JSON say the same",
         told["export"]["integrity"] == record == in_json["export"]["integrity"] and
         shown["state"] == told["state"] == in_json["state"] == record["state"] == "completed with warnings" and
         {c["key"]: c["state"] for c in in_json["checks"]} == states(told) and
         all(states(told)[k] == v for k, v in record["checks"].items()) and
         "frames missing" in json.dumps(row), state=record["state"], row=[v for v in row.values() if isinstance(
             v, str) and "missing" in v][:2])
    plain = counted(saved)
    missing = record["missing_count"]
    wrong = [c for c in told["checks"] if c["state"] == "passed" and ("All 60" in c["detail"] or "60 frames" in
                                                                       c["detail"])]
    step(39, "frames that are missing are nowhere called present", missing > 0 and plain["pictures"] == 60 - missing
         == record["written"] == record["counts"]["in_file"] and states(told)["source"] ==
         "completed with warnings" and f"{60 - missing} of 60 frames" in details(told)["source"] and not wrong and
         "not in the file" in (A.out / "38 report of the recovery.txt").read_text("utf-8"),
         missing=record["missing"], pictures_in_the_file=plain["pictures"], said=details(told)["source"])
    # That video's decoder passed over the damage without a word. This one's gives up on a piece of the file.
    w.save("39 project")
    d.open(FILMS / "refused small.mp4")
    gave_up = w.job(lambda: s.work.export(str(A.out / "40 refused piece.mp4"), ExportSettings(), False, recover=True))
    told = w.report(gave_up, "40 report with a refused piece")
    record = gave_up.reply.get("integrity") or {}
    in_json = json.loads((A.out / "40 report with a refused piece.json").read_text("utf-8"))
    step(40, "a piece of the file that the decoder refused is told in the record, the window, the text and the JSON",
         gave_up.state == "done" and record["damaged_pieces"] > 0 and
         states(told)["decoding"] == "completed with warnings" and "refused by the decoder" in
         details(told)["decoding"] and "damaged" in record["recovery"]["used"] and
         in_json["export"]["integrity"]["damaged_pieces"] == record["damaged_pieces"] and
         "refused by the decoder" in (A.out / "40 report with a refused piece.txt").read_text("utf-8") and
         told["shown_in_the_window"]["state"] == "completed with warnings", pieces=record["damaged_pieces"],
         missing=record["missing"], said=details(told)["decoding"], recovery=details(told)["recovery"])
    w.close()


# -- stage 5: giving the finished video its name
def claim() -> None:
    """Another program: as soon as an export is being written in this folder, it takes the name for itself."""
    target, content = Path(A.more[0]), A.more[1].encode()
    end = time.monotonic() + 600
    while time.monotonic() < end and not list(target.parent.glob(f"{target.stem}.exporting-*")):
        time.sleep(0.002)
    with open(target, "xb") as f:
        f.write(content)
    print("claimed", flush=True)


def hold() -> None:
    """Another program: has the file open, as a player or a virus scanner would, until told to let go."""
    target, stop = Path(A.more[0]), Path(A.more[1])
    with open(target, "rb"):
        print("holding", flush=True)
        while not stop.exists():
            time.sleep(0.05)


def other_program(part: str, *more) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-u", __file__, part, *map(str, more), "--out", str(A.out)],
                            stdout=subprocess.PIPE, text=True, env=dict(os.environ))


def without_links(folder: Path) -> dict:
    """Step 43, with the production function in this process: the ways of taking a name in one step are not there."""
    import errno

    import cleanframe.pipeline.export as exporter

    found, real_link, real_rename = {}, os.link, os.rename
    for name, patch in (("no hard links", {"link": None}), ("no hard links and no exclusive rename",
                                                             {"link": None, "rename": None})):
        partial, target = folder / "43.exporting-abcd.mp4", folder / "43 theirs.mp4"
        partial.write_bytes(b"the finished video " * 5000)
        target.write_bytes(b"somebody else's file")

        def refuse(*_a, **_k):
            raise OSError(errno.EPERM, "Operation not permitted")

        try:
            if "link" in patch:
                os.link = refuse
            if "rename" in patch and os.name != "nt":
                os.rename = refuse
            placed = exporter._publish(partial, target, False)
        finally:
            os.link, os.rename = real_link, real_rename
        found[name] = {"saved_as": placed.name, "whole": placed.read_bytes() == b"the finished video " * 5000,
                       "theirs_unchanged": target.read_bytes() == b"somebody else's file",
                       "left_over": sorted(p.name for p in folder.glob("43*exporting*"))}
        placed.unlink()
        target.unlink()
    return found


def publication() -> None:
    from cleanframe.project import ExportSettings

    w = Window()
    d, s = w.d, w.s
    d.open(FILMS / "healthy small.mp4")
    w.paint(BOX, "opencv")
    folder = A.out / "41 folder"
    folder.mkdir(exist_ok=True)
    for old in folder.iterdir():
        old.unlink()
    target = folder / "film.mp4"
    other = other_program("claim", target, "another program's file")
    done = w.export(target)
    said = other.communicate(timeout=60)[0]
    saved = Path(done.reply.get("path", ""))
    step(41, "while the export is written, another program takes its name", "claimed" in said and
         done.state == "done", other_program=said.strip(), asked_for=target.name, saved_as=saved.name)
    record = done.reply["integrity"]["publication"]
    step(42, "the other program's file is as it was, and the video is beside it under a numbered name",
         target.read_bytes() == b"another program's file" and saved.name == "film (2).mp4" and
         counted(saved)["pictures"] == 60 and record["name"] == "film (2).mp4" and record["asked"] == "film.mp4" and
         sorted(p.name for p in folder.iterdir()) == ["film (2).mp4", "film.mp4"], record=record)
    found = without_links(folder)
    step(43, "where a file system lacks the usual single steps, the name is still taken without replacing",
         all(f["whole"] and f["theirs_unchanged"] and f["saved_as"] == "43 theirs (2).mp4" and not f["left_over"]
             for f in found.values()), found=found, how="the production function _publish, in this process; the "
         "same cases run as tests on Linux in CI, where os.rename can be taken away as well")
    # The name is in use by another program and replacing it was agreed to: Windows does not let go of it.
    locked, stop = folder / "locked.mp4", folder / "let go"
    locked.write_bytes(b"a file that another program has open")
    holder = other_program("hold", locked, stop)
    assert holder.stdout.readline().strip() == "holding"
    try:
        failed = w.job(lambda: s.work.export(str(locked), ExportSettings(), True, replace=True))
        kept = Path(failed.finished.get("file") or "-")
        row = w.row(failed)
        report = w.report(failed, "44 report of the kept export")
        step(44, "the finished video is not lost: it is kept beside the name, and the job says how to save it",
             failed.state == "failed" and kept.is_file() and ".finished-" in kept.name and
             counted(kept)["pictures"] == 60 and locked.read_bytes() == b"a file that another program has open" and
             row["kept"] and states(report)["publication"] == "failed" and states(report)["frames"] == "passed"
             and kept.name in details(report)["publication"], said=failed.error, kept=kept.name,
             checks=states(report))
    finally:
        stop.write_text("", "utf-8")
        holder.wait(30)
        stop.unlink()
    (A.out / "kept-before.json").write_text(json.dumps({"id": failed.id, "kept": str(kept), "sum": sha(kept)}),
                                            "utf-8")
    w.close()


def kept() -> None:
    from cleanframe.quick import dialogs

    was = json.loads((A.out / "kept-before.json").read_text("utf-8"))
    kept_file = Path(was["kept"])
    w = Window()
    d, s = w.d, w.s
    back = w.q.find(was["id"])
    s.commands.run("queue")
    d.settle()
    d.shot(A.out / "45 kept after restart.png")
    row = w.row(back) if back else {}
    step(45, "after closing and starting again the job still has its finished video, and offers to save it",
         back is not None and back.state == "failed" and back.finished.get("file") == str(kept_file) and
         sha(kept_file) == was["sum"] and row.get("kept") and row.get("again"), said=back.error if back else None)
    files = run_files()
    wanted = A.out / "46 another folder" / "wanted.mp4"
    wanted.parent.mkdir(exist_ok=True)
    wanted.unlink(missing_ok=True)
    dialogs.Dialogs.pick = lambda _s, *_a, **_k: str(wanted)
    s.work.act("redirect", back.id)
    d.until(lambda: back.state != "failed", 30, "saving it elsewhere")
    w.done(allow_failed=True)
    record = back.reply.get("integrity", {})
    step(46, "'Save elsewhere' puts it in another folder: the same video, nothing made again",
         back.state == "done" and sha(wanted) == was["sum"] and not kept_file.exists() and run_files() == files and
         record.get("publication", {}).get("later") is True and record.get("state") == "passed" and
         back.reply.get("published_later"), saved_as=str(wanted.relative_to(A.out)), record=record.get(
             "publication"))
    w.close()


# -- stage 6: reports
def reports() -> None:
    from cleanframe.desk import report as reporting
    from cleanframe.project import ExportSettings

    w = Window()
    d, s = w.d, w.s
    d.open(FILMS / "healthy small.mp4")
    w.paint(BOX, "opencv")
    good = w.export(A.out / "47 healthy.mp4")
    healthy = w.report(good, "47 report of a healthy job")
    step(47, "the report of a healthy job: passed, and each check says what it rests on", good.state == "done" and
         healthy["state"] == "passed" and set(states(healthy).values()) <= {"passed", "not applicable"} and
         "decoded" in details(healthy)["order"], checks=states(healthy), order=details(healthy)["order"])
    w.save("47 project")
    d.open(FILMS / "damaged long.mp4")
    w.paint(BOX, "sttn")
    job = w.job(lambda: s.work.start("rest"))
    recovered = w.job(lambda: s.work.export(str(A.out / "48 recovered.mp4"), ExportSettings(), True, recover=True))
    told = w.report(recovered, "48 report of a recovered job")
    step(48, "the report of a recovered job: completed with warnings, with what was left out",
         recovered.state == "done" and told["state"] == "completed with warnings" and
         states(told)["recovery"] == "completed with warnings" and recovered.reply["integrity"]["missing_count"] > 0,
         missing=recovered.reply["integrity"]["missing_count"], checks=states(told))
    refused = w.job(lambda: s.work.export(str(A.out / "49 refused.mp4"), ExportSettings(), True))
    failed = w.report(refused, "49 report of a failed job")
    step(49, "the report of a failed job: failed, with the reason, and no check of a file that was never made",
         refused.state == "failed" and failed["state"] == "failed" and states(failed)["job"] == "failed" and
         not (A.out / "49 refused.mp4").exists() and "passed" not in {states(failed)[k] for k in
                                                                     ("frames", "order", "timing", "publication")},
         said=refused.error, checks=states(failed))
    long = w.report(job, "50 report with many stand-ins")
    area = long["reconstruction"]["areas"][0]
    whole = reporting.whole(long)
    complete = long.get("complete_records") or {}
    listed = area["stood_in"]
    step(50, "a report with more than 60 exceptional records: the first 60 are shown, the count is true, and "
         "the whole list is kept beside the queue", job.state == "done" and listed["count"] > 60 and
         len(listed["listed"]) == 60 and whole.get("available") and
         len(whole["stand_ins"]) == listed["count"] and Path(complete.get("file", "-")).is_file(),
         records=listed["count"], shown=len(listed["listed"]), whole_list=Path(complete.get("file", "-")).name)
    text, data = (A.out / "50 report with many stand-ins.txt").read_text("utf-8"), json.loads(
        (A.out / "50 report with many stand-ins.json").read_text("utf-8"))
    step(51, "reports are saved as text and as JSON", len(text) > 500 and data["format"] == long["format"] and
         len(data["complete_records"]["stand_ins"]) == listed["count"] and
         f"{listed['count']}" in text, text_characters=len(text),
         json_records=len(data["complete_records"]["stand_ins"]))
    same = []
    for name, report, task in (("47 report of a healthy job", healthy, good),
                               ("48 report of a recovered job", told, recovered),
                               ("49 report of a failed job", failed, refused)):
        data = json.loads((A.out / f"{name}.json").read_text("utf-8"))
        text = (A.out / f"{name}.txt").read_text("utf-8")
        record = task.reply.get("integrity") or (task.details if "checks" in task.details else {})
        same.append(data["state"] == report["state"] == report["shown_in_the_window"]["state"] and
                    f"Result: {reporting.LABEL[report['state']]}" in text and
                    {c["key"]: c["state"] for c in data["checks"]} == states(report) and
                    all(states(report).get(k) == v for k, v in record.get("checks", {}).items()))
    step(52, "what a person reads and what a program reads say the same, for all three", same == [True] * 3,
         compared=["window", "text", "JSON", "the export's own record"])
    w.close()


def regression() -> None:
    tool = [sys.executable, str(ROOT / "tools" / "visual_regression.py")]
    plan = ["--scenarios", "flat_colour,hard_cut", "--engines", "opencv", "--sizes", "180p", "--frames", "8"]
    out = A.out / "53 visual regression"
    env = dict(os.environ)

    def run(name: str, *more) -> subprocess.CompletedProcess:
        return subprocess.run([*tool, str(out / name), *plan, *map(str, more)], env=env, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=900)

    first = run("baseline run", "--write-baseline", out / "baseline.json")
    good = run("compared", "--baseline", out / "baseline.json")
    line = next((x for x in good.stdout.splitlines() if "historical comparison" in x), "")
    step(53, "visual regression against a baseline that fits: every case is judged, and the run ends with 0",
         first.returncode == 0 and good.returncode == 0 and "passed, all 2 cases" in line, said=line.strip(),
         result=good.stdout.strip().splitlines()[-1])
    body = json.loads((out / "baseline.json").read_text("utf-8"))
    for case in body["cases"]:
        case["scenario"] = "another_" + case["scenario"]
    (out / "mismatched.json").write_text(json.dumps(body), "utf-8")
    cut = dict(body, cases=body["cases"][:1])
    cut["cases"][0]["scenario"] = "flat_colour"
    (out / "one of two.json").write_text(json.dumps(cut), "utf-8")
    bad = run("mismatched", "--baseline", out / "mismatched.json")
    half = run("one of two", "--baseline", out / "one of two.json")
    allowed = run("mismatched allowed", "--baseline", out / "mismatched.json", "--allow-partial-baseline",
                  "--cross-hardware")
    lines = [next((x.strip() for x in r.stdout.splitlines() if "historical comparison" in x), "")
             for r in (bad, half, allowed)]
    step(54, "the same against baselines that do not fit: none of its cases, and only one of two",
         bad.returncode != 0 and half.returncode != 0, exit_codes=[bad.returncode, half.returncode], said=lines[:2])
    step(55, "neither ends with 0 or is called passed, whatever is allowed on the command line",
         (bad.returncode, half.returncode, allowed.returncode) == (4, 3, 4) and
         not any("passed" in x for x in lines) and "UNAVAILABLE" in lines[0] and "INCOMPLETE" in lines[1] and
         "UNAVAILABLE" in lines[2], exit_codes=[bad.returncode, half.returncode, allowed.returncode], said=lines)


# -- stage 7: what versions before made
def made_before(source: Path, film: Path, project_file: Path) -> None:
    """Runs with the source of another version (CLEANFRAME_SOURCE): a project and finished results as that version
    makes them, in the data folder that this version is given afterwards."""
    import numpy as np

    import cleanframe
    from cleanframe.masks import MaskDocument, RefineSettings
    from cleanframe.media import probe
    from cleanframe.pipeline.reconstruct import Engines, Job
    from cleanframe.project import ExportSettings, ProcessSettings, Project

    assert Path(cleanframe.__file__).resolve().is_relative_to(source), cleanframe.__file__
    info, index = probe(film)
    doc = MaskDocument(info.width, info.height, len(index))
    for k, paint in enumerate(np.load(film.with_name(f"{film.stem} paint.npy"))):
        if k:
            doc.add_layer(record=False)
        doc.layer.name = AREAS[k]
        doc.layer.bitmap = np.where(paint, 255, 0).astype(np.uint8)
        doc.layer.touch()
    project = Project(info.identity(), (info.width, info.height), doc, RefineSettings.for_height(info.height),
                      ProcessSettings(backend="lama"), ExportSettings())
    project.save(project_file)
    engines = Engines()
    done = Job(project, info, index, engines, lambda *a, **k: None).run([(0, len(index))])
    engines.unload()
    print("VERSION", cleanframe.__version__, "from", Path(cleanframe.__file__).parent, flush=True)
    print("MADE", done.frames_rendered, "frames in", len(run_files()), "files", flush=True)
    assert done.frames_rendered == 3 * len(index), done.frames_rendered


def old() -> None:
    made_before(A.old, FILMS / "from the version before.mp4", A.out / "before.cleanframe")


def older() -> None:
    made_before(A.older, FILMS / "from an older version.mp4", A.out / "older.cleanframe")


def compatible() -> None:
    project = A.out / "before.cleanframe"
    if not A.old or not project.exists():
        why = "no --old folder was given" if not A.old else "the version before made no project"
        for n, what in ((56, "a project of phase 1.4D opens"), (57, "its finished results are used again")):
            step(n, what, NOT_PERFORMED, why=why)
    else:
        w = Window()
        d, s = w.d, w.s
        files = run_files()
        d.open(project)
        doc = s.edit.document
        step(56, "a project saved by phase 1.4D opens, with its areas", s.project_path == project and
             len(doc.layers) == 3 and all(not x.is_empty() for x in doc.layers) and
             doc.settings_of(doc.layers[0]).backend == "lama", areas=[x.name for x in doc.layers],
             made_by=(A.out / "old-version.txt").read_text("utf-8").strip())
        target = A.out / "57 from results of 1.4D.mp4"
        target.unlink(missing_ok=True)
        out = w.export(target)
        made = out.reply.get("summary", {}) or {}
        step(57, "its finished results are used as they are: nothing is made again, no file is touched",
             out.state == "done" and run_files() == files and len(files) > 0 and made.get("frames_rendered", 0) == 0
             and made.get("frames_reused", 0) == 3 * 48 and counted(target)["pictures"] == 48, files=len(files),
             frames_used_again=made.get("frames_reused"))
        w.close()
    project = A.out / "older.cleanframe"
    if not A.older or not project.exists():
        step(58, "results that do not say how they were made", NOT_PERFORMED,
             why="no --older folder was given" if not A.older else "the older version made no project")
        return
    w = Window()
    d, s = w.d, w.s
    files = run_files()
    d.open(project)
    target = A.out / "58 from older results.mp4"
    target.unlink(missing_ok=True)
    usual = w.export(target)
    made = usual.reply.get("summary", {}) or {}
    report = w.report(usual, "58 report with older results")
    area = (report.get("reconstruction") or {"areas": [{}]})["areas"][0]
    used = usual.state == "done" and made.get("frames_rendered", 0) == 0 and run_files() == files
    s.limit("strict_input", True)
    d.settle()
    kept = run_files() == files  # Kept out now, and not touched by that.
    strict = w.job(lambda: s.work.start("span", span=(0, 12)))
    again = strict.reply.get("summary", {}) or {}
    after = run_files()

    def stretch(name: str) -> tuple:  # The area, the run and the frames a result holds; its size is the rest.
        return (str(Path(name).parent), *Path(name).name.split("-")[:4])

    gone, new = [k for k in files if k not in after], [k for k in after if k not in files]
    step(58, "results of a version before 0.4.0-preview.3 do not say how they were made: they are used as ever, the "
         "report says that nothing is recorded for them; under 'Only from frames that can be read' they are kept out "
         "and not touched, and a result goes only when the job has made that stretch again",
         used and bool(area.get("runs_without_record")) and kept and strict.state == "done" and
         again.get("frames_rendered", 0) >= 12 and gone and sorted(map(stretch, gone)) == sorted(map(stretch, new))
         and all(after[k] == v for k, v in files.items() if k not in gone),
         made_by=(A.out / "older-version.txt").read_text("utf-8").strip(), usual_way_made_again=made.get(
             "frames_rendered", 0), without_record=area.get("runs_without_record"), untouched_while_kept_out=kept,
         strict_made_again=again.get("frames_rendered"), replaced_by_a_new_result_for_the_same_frames=len(gone),
         old_results_left_as_they_were=len(files) - len(gone), states=[usual.state, strict.state])
    w.close()


def classic() -> None:
    """The classic window: started, a video opened, an area painted, exported where a file is."""
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication

    from cleanframe.desk import previews
    from cleanframe.project import ExportSettings
    from cleanframe.ui import window

    app = QApplication.instance() or QApplication(sys.argv[:1])

    def until(what, seconds=120.0) -> None:
        end = time.monotonic() + seconds
        while not what():
            app.processEvents()
            time.sleep(0.01)
            assert time.monotonic() < end, "waited too long"

    said = []
    window.tell = lambda parent, title, text, detail="", kind=None: said.append((title, text))
    window.ask = lambda parent, title, text, *more: said.append((title, text)) or True
    w = window.Window()
    replies, events = [], []
    w._exported = replies.append
    real = w._job_event
    w._job_event = lambda message: (events.append(sorted(message)), real(message))[1]
    w.show()
    step(59, "the classic window is started", w.isVisible() and type(w).__module__ == "cleanframe.ui.window",
         title=w.windowTitle())
    w.open(str(FILMS / "damaged small.mp4"))
    until(lambda: w.viewport.shown)
    w.panel.preset.setCurrentIndex(w.panel.preset.findData("opencv"))
    w.tool_buttons["rect"].click()
    v = w.viewport
    a, b = (v.transform().map(QPointF(*p)) for p in (BOX[:2], BOX[2:]))
    left, none = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    for kind, at in [(QEvent.Type.MouseButtonPress, a), *((QEvent.Type.MouseMove, a + (b - a) * k / 8)
                                                         for k in range(1, 9)), (QEvent.Type.MouseButtonRelease, b)]:
        app.sendEvent(v, QMouseEvent(kind, at, v.mapToGlobal(at), left, left, none))
    target = A.out / "60 classic.mp4"
    target.write_bytes(b"what was here before")
    (A.out / "60 classic (2).mp4").unlink(missing_ok=True)
    w.start_export(str(target), ExportSettings(), True, recover=True)  # As its dialog starts it: no leave to replace.
    until(lambda: replies or (said and not w.job))
    reply = replies[0] if replies else {}
    saved = Path(reply.get("path", "-"))
    step(60, "what both windows share holds here too: an export does not replace a file without leave, tells what "
         "the engine tells on its way without an error, and is called what its record says", bool(replies) and
         target.read_bytes() == b"what was here before" and saved.name == "60 classic (2).mp4" and
         counted(saved)["pictures"] == reply["integrity"]["written"] < 60 and
         previews.qualified(reply) == "Saved with frames missing" and any("partial" in e for e in events) and
         any("validated" in e for e in events), saved_as=saved.name, called=previews.qualified(reply),
         news_on_the_way=sorted({k for e in events for k in e} - {"event"}), said=said[:2])
    w.job, w._dirty = "", False
    w.close()
    assert isolated.PICTURE.changes() == []


def packaged() -> None:
    from cleanframe.media import probe

    if not A.app or not (A.app / "CleanFrameWorker.exe").is_file():
        for n in (61, 62):
            step(n, "the packaged preview", NOT_PERFORMED, why="no --app folder with CleanFrameWorker.exe")
        return
    worker = A.app / "CleanFrameWorker.exe"
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}  # Nothing of the source checkout.

    def run(*args, seconds=900) -> subprocess.CompletedProcess:
        return subprocess.run([str(worker), *map(str, args)], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=seconds, env=env, cwd=str(A.app))

    version = run("--version").stdout.strip()
    gui = subprocess.Popen([str(A.app / "CleanFrame.exe"), "--new"], env=env, cwd=str(A.app))
    time.sleep(12)
    alive = gui.poll() is None
    gui.terminate()  # Started here, a moment ago.
    gui.wait(30)
    step(61, "the packaged preview starts by itself, outside the checkout: its window and its engine",
         "0.4.0-preview.4" in version and alive and not A.app.is_relative_to(ROOT / "src"), version=version,
         app=str(A.app), window_stayed_open_seconds=12)
    whole, short, again = A.out / "62 packaged.mp4", A.out / "62 packaged damaged.mp4", A.out / "62 packaged (2).mp4"
    for f in (whole, short, again):
        f.unlink(missing_ok=True)
    rect = "40,150,240,50"
    doctor = run("doctor").stdout
    good = run("clean", FILMS / "healthy small.mp4", whole, "--rect", rect, "--engine", "lama")
    # What the packaged engine wrote into its own results about how they were made, read here as files.
    from cleanframe.pipeline.store import RunStore, named

    heads = []
    for name in run_files():
        path = Path(os.environ["CLEANFRAME_RESULTS"]) / name
        heads.append(RunStore(path.parent).head(named(path)))
    how = sorted({(h.get("app"), h.get("engine"), h.get("device")) for h in heads})
    twice = run("clean", FILMS / "healthy small.mp4", whole, "--rect", rect, "--engine", "lama")
    strict = run("clean", FILMS / "damaged small.mp4", short, "--rect", rect, "--engine", "opencv")
    refused = strict.returncode != 0 and not short.exists()
    recover = run("clean", FILMS / "damaged small.mp4", short, "--rect", rect, "--engine", "opencv", "--recover")
    frames = len(probe(short)[1]) if short.is_file() else 0
    step(62, "the packaged preview does real AI work on the graphics card, without the source: a strict export, "
         "the same again beside it and not over it, a refusal, a recovery", good.returncode == 0 and
         counted(whole)["pictures"] == 60 and how == [("0.4.0-preview.4", "lama", "cuda")] and
         twice.returncode == 0 and again.is_file() and counted(again)["pictures"] == 60 and
         refused and recover.returncode == 0 and 0 < frames < 60, version=version,
         its_results_say=[list(x) for x in how], results=len(heads),
         it_says_of_itself=[" ".join(x.split()) for x in doctor.splitlines() if x.startswith(("gpu", "lama"))][:3],
         second_export_saved_as=again.name if again.is_file() else None, frames_recovered=frames,
         refusal=[x for x in strict.stderr.splitlines() if "read" in x and "Stand-ins" not in x][:1],
         codes=[good.returncode, twice.returncode, strict.returncode, recover.returncode])


def check() -> None:
    changed = isolated.PICTURE.changes()
    homes = [str(p) for p in isolated.real_homes()]
    step(63, "the real CleanFrame data of this computer is as it was", changed == [], protected=len(homes),
         changed=changed, note="also compared when each part ended; a difference ends a part with exit code 3")
    if A.tests and A.tests.is_file():
        last = [x for x in A.tests.read_text("utf-8", errors="replace").splitlines() if "passed" in x][-1:]
        text = last[0] if last else ""
        step(64, "every regression suite ran to its end", bool(last) and " failed" not in text and "error" not in
             text and "0 parts with problems" in text, said=text, file=A.tests.name)
    else:
        step(64, "every regression suite ran to its end", NOT_PERFORMED, why="no --tests file was given")


def everything() -> int:
    import shutil

    A.out.mkdir(parents=True, exist_ok=True)
    STATE.unlink(missing_ok=True)
    for home in A.out.glob("home-*"):  # Made by an earlier run of this program, and by nothing else.
        if home.is_dir():
            shutil.rmtree(home)
        else:
            home.unlink()
    log = (A.out / "walkthrough.log").open("w", encoding="utf-8")
    codes = {}
    for n, part in enumerate(PARTS):
        if (part == "old" and not A.old) or (part == "older" and not A.older):
            continue
        print(f"STEP {n}/{len(PARTS)} {part}", flush=True)
        command = [sys.executable, "-u", __file__, part, "--out", str(A.out)]
        for name in ("old", "older", "app", "tests"):
            if getattr(A, name):
                command += [f"--{name}", str(getattr(A, name))]
        env = dict(os.environ, PYTHONUTF8="1")
        if part in ("old", "older"):
            env["CLEANFRAME_SOURCE"] = str(getattr(A, part))
        done = subprocess.run(command, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
        codes[part] = done.returncode
        shown = [x for x in done.stdout.splitlines() if x[:13].strip() in ("ok", "WRONG", NOT_PERFORMED)]
        print("\n".join(shown), flush=True)
        log.write(f"=== {part}: exit {done.returncode}\n{done.stdout}\n{done.stderr[-6000:]}\n")
        log.flush()
        if part in ("old", "older") and done.returncode == 0:
            (A.out / f"{part}-version.txt").write_text(next((x for x in done.stdout.splitlines()
                                                             if x.startswith("VERSION")), ""), "utf-8")
        if done.returncode:
            print(f"  the part '{part}' ended with {done.returncode}: {done.stderr.strip().splitlines()[-1:]}",
                  flush=True)
    return summary(codes)


def summary(codes: dict | None = None) -> int:
    """Writes ``walkthrough.md`` from what the parts found."""
    steps = json.loads(STATE.read_text("utf-8")) if STATE.exists() else []
    numbers = {s["step"] for s in steps}
    wrong = [s for s in steps if s["state"] == "WRONG"] + [
        {"step": n, "what": "never reached", "state": "WRONG"} for n in range(1, TOTAL + 1) if n not in numbers]
    left = [s for s in steps if s["state"] == NOT_PERFORMED]
    shown = {s["step"] for s in steps if s["state"] == "ok"} - {s["step"] for s in wrong + left}
    lines = ["# Acceptance walkthrough of phase 1.4D.1", "", time.strftime("%Y-%m-%d %H:%M"), "",
             f"{len(shown)} of {TOTAL} steps shown, {len({s['step'] for s in wrong})} wrong or never reached, "
             f"{len({s['step'] for s in left})} not performed."
             + (f" Exit codes of the parts: {codes}" if codes else ""), "",
             "| Step | | State | What was found |", "|---:|---|---|---|"]
    for s in sorted(steps + [w for w in wrong if w["what"] == "never reached"], key=lambda s: s["step"]):
        found = {k: v for k, v in s.items() if k not in ("step", "what", "state", "part")}
        lines.append(f"| {s['step']} | {s['what']} | {s['state']} | "
                     f"{json.dumps(found, default=str, ensure_ascii=False)[:700].replace('|', '/')} |")
    (A.out / "walkthrough.md").write_text("\n".join(lines) + "\n", "utf-8")
    print("\n".join(lines[:5]), flush=True)
    print(f"FINISHED {A.out / 'walkthrough.md'}", flush=True)
    return 1 if wrong or any((codes or {}).values()) else 2 if left else 0


if __name__ == "__main__":
    if A.part == "all":
        raise SystemExit(everything())
    if A.part == "summary":
        raise SystemExit(summary())
    globals()[A.part]()
