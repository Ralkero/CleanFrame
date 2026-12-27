"""The acceptance walkthrough of phase 1.4D: 27 steps in the real window, with the AI engines on the graphics card.

    python tools/hidden_desktop.py python tools/walkthrough.py all --out FOLDER [--old SRC] [--app DIR] [--tests FILE]

``all`` runs the parts below one after the other, each as a program of its own, because closing CleanFrame and starting
it again is part of what is shown. Every video is drawn by ``evaluation/scenarios.py`` or made here, so for each the
picture without the overlay is known; nothing of a person's is opened. Everything is kept in FOLDER: its own settings,
queue, results, the films, pictures of the window, the reports, and ``walkthrough.md``.

    --old SRC     the ``src`` folder of the audited version. It makes a project and finished results, which this
                  version then has to open and use (steps 24 and 26). Without it those two are "not performed".
    --app DIR     the packaged preview (the folder with CleanFrameWorker.exe), for step 25
    --tests FILE  the output of ``tools/test.py``, for step 27

A step prints ``ok``, ``WRONG`` or ``not performed``. ``all`` ends with 1 if any step is wrong and with 2 if one was not
performed. Nothing is ever counted as shown because it was skipped.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PARTS = ("films", "old", "healthy", "cuts", "damaged", "queue", "restore", "failure", "packaged", "check")
ARGS = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ARGS.add_argument("part", choices=["all", "summary", *PARTS])
ARGS.add_argument("--out", type=lambda p: Path(p).resolve(), required=True)
ARGS.add_argument("--old", type=lambda p: Path(p).resolve())
ARGS.add_argument("--app", type=lambda p: Path(p).resolve())
ARGS.add_argument("--tests", type=lambda p: Path(p).resolve())
A = ARGS.parse_args()
sys.path.insert(0, str(ROOT / "tools"))
import isolated  # noqa: E402

# Each demonstration has a data folder of its own, so that the queue of one is not found by the next. Those that
# belong together share one: the queue before and after closing, and the version before with this one.
HOME = A.out / ("home-" + {"restore": "queue", "old": "before", "check": "before"}.get(A.part, A.part))
if A.part not in ("all", "summary"):
    isolated.enter(HOME, models=True)
FILMS, STATE = A.out / "films", A.out / "steps.json"
N4K, AREAS = 48, ("Logo", "Clock", "Banner")
NOT_PERFORMED = "not performed"

import numpy as np  # noqa: E402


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
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def run_files() -> dict[str, tuple[int, int]]:
    from cleanframe.pipeline import store

    return {str(p): (p.stat().st_size, p.stat().st_mtime_ns) for p in Path(store.Library().root).rglob("*.run")}


def sound(path: Path) -> list[bytes]:
    import av

    with av.open(str(path)) as c:
        return [bytes(p) for p in c.demux(audio=0) if p.size]


def pictures(path: Path, frames: list[int]) -> dict[int, np.ndarray]:
    import av

    out = {}
    with av.open(str(path)) as c:
        for i, frame in enumerate(c.decode(video=0)):
            if i in frames:
                out[i] = frame.to_ndarray(format="rgb24")
    return out


def scene(name: str, frames: int, height: int, width: int):
    from cleanframe.evaluation.scenarios import SCENARIOS

    return SCENARIOS[name](frames, height, width)


def boxes(s) -> list[tuple[int, int, int, int]]:
    """What a person would drag for each area: the rectangle around its paint."""
    out = []
    for layer in s.layers:
        ys, xs = np.nonzero(layer.paint)
        out.append((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
    return out


# -- the films
def films() -> None:
    import av

    from cleanframe.evaluation import synth

    FILMS.mkdir(parents=True, exist_ok=True)
    for name, kind, n, h, w in (("healthy 4K", "several_areas", N4K, 2160, 3840),
                                ("strong colours", "saturated_cuts", 48, 1080, 1920),
                                ("from the version before", "several_areas", 48, 540, 960)):
        s = scene(kind, n, h, w)
        synth.write_video(FILMS / f"{name}.mp4", s.source, fps=24, options={"crf": "12", "g": "24"})
        synth.write_video(FILMS / f"{name} (true picture).mp4", s.truth, fps=24, options={"crf": "12", "g": "24"},
                          audio=False)
        if "before" in name:  # The version before has no scenes of its own, so it is handed what to paint.
            np.save(FILMS / "before paint.npy", np.stack([x.paint for x in s.layers]))
    frames = synth.moving_camera(60, 240, 320, seed=6)
    for k in range(60):  # Every frame is unlike its neighbours, so a repeated one can be told.
        frames[k, 16:48, (k * 5) % 280 : (k * 5) % 280 + 32] = 255
    good = synth.write_video(FILMS / "healthy small.mp4", frames, fps=24, codec="libx265",
                             options={"crf": "22", "x265-params": "keyint=10:log-level=none"})
    with av.open(str(good)) as c:
        packets = sorted((p.pts, p.pos, p.size) for p in c.demux(c.streams.video[0]) if p.size)
    data = bytearray(good.read_bytes())
    _, pos, size = packets[23]
    data[pos + 8 : pos + size] = bytes(size - 8)
    (FILMS / "damaged.mp4").write_bytes(data)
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

    def report(self, task, name: str) -> dict:
        """Open the job's report in the window, keep a picture and both saved forms, and hand back what it says."""
        from cleanframe.desk import report as reporting

        self.s.commands.run(f"queue.report {task.id}")
        self.d.settle()
        self.d.spin(0.4)
        assert self.d.find("report state").property("text") == self.s.work.jobReport["label"], "the report sheet"
        self.d.shot(A.out / f"{name}.png")
        self.d.click("report details")
        self.d.spin(0.3)
        self.d.shot(A.out / f"{name} details.png")
        shown = dict(self.s.work.jobReport)
        made = reporting.make(task)
        (A.out / f"{name}.txt").write_text(reporting.text(made), "utf-8")
        (A.out / f"{name}.json").write_text(reporting.as_json(made), "utf-8")
        self.d.key("Escape")
        self.d.spin(0.4)
        assert not self.d.there("report state"), "the report sheet did not close"
        assert shown["state"] == made["state"], (shown["state"], made["state"])
        return made

    def close(self) -> None:
        assert isolated.PICTURE.changes() == [], isolated.PICTURE.changes()
        self.d.close()


def states(report: dict) -> dict:
    return {c["key"]: c["state"] for c in report["checks"]}


def error_inside(path: Path, truth: Path, s, frames: list[int]) -> tuple[float, float]:
    """Mean difference to the true picture inside what was painted: of the file, and of the video as it was."""
    got, real = pictures(path, frames), pictures(truth, frames)
    mask = np.any([x.paint for x in s.layers], 0)
    mine = float(np.mean([np.abs(got[i].astype(int) - real[i])[mask].mean() for i in frames]))
    before = float(np.mean([np.abs(s.source[i].astype(int) - s.truth[i])[mask].mean() for i in frames]))
    return round(mine, 2), round(before, 2)


def healthy() -> None:
    from cleanframe.media import probe

    film, truth = FILMS / "healthy 4K.mp4", FILMS / "healthy 4K (true picture).mp4"
    scenario = scene("several_areas", N4K, 2160, 3840)
    w = Window()
    d, s = w.d, w.s
    step(1, "CleanFrame is started: the new window, with its engine", d.window.isVisible() and s.info is None,
         version=__import__("cleanframe").__version__)
    d.open(film)
    step(2, "a healthy 4K video is open", (s.info.width, s.info.height, len(s.index)) == (3840, 2160, N4K),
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
    step(4, "a real AI reconstruction ran on the graphics card", first.state == "done" and cards == ["cuda"] and
         made.get("frames_rendered", 0) >= 3 * N4K and len(run_files()) > len(files_before),
         frames_made=made.get("frames_rendered"), devices=cards, gpu=first.reply["diagnostics"].get("hardware"),
         seconds=round(first.worked(), 1), scale=made.get("scale"))
    files = run_files()
    s.work.start("rest")
    d.spin(1.5)
    w.done()
    again = [t for t in w.q.tasks if t.id != first.id]
    step(5, "asking again makes nothing again: what is finished is used", run_files() == files and len(files) > 0 and
         all(t.reply.get("summary", {}).get("frames_rendered", 0) == 0 for t in again),
         said=s.work.report, new_jobs=len(again), files=len(files),
         frames_used_again=[t.reply.get("summary", {}).get("frames_reused") for t in again])
    report = w.report(first, "06 report of the reconstruction")
    area = report["reconstruction"]["areas"][0]
    lowest = min(x["lowest_scale"] for x in report["reconstruction"]["areas"])
    full = lowest == 1.0  # At 4K the planner may make the crop smaller to fit the graphics memory. Then it says so.
    step(6, "the report of that job says what ran, and at what size", states(report)["engine"] ==
         states(report)["device"] == "passed" and area["engines_recorded"] == ["propainter"] and
         (states(report)["scale"] == "passed") == full and lowest == made.get("scale") and
         report["state"] == ("passed" if full and states(report)["memory"] == "passed" else "completed with warnings"),
         state=report["state"], checks=states(report), model=area["models_recorded"], lowest_size=lowest,
         said=list(report["warnings"]),
         inference_size=area.get("inference_size"), window=area["windows_recorded"])
    target = A.out / "09 whole.mp4"
    target.unlink(missing_ok=True)
    whole = w.export(target)
    exported = w.report(whole, "09 report of the export")
    step(9, "a strict export of the whole video is saved, every check passed", whole.state == "done" and
         target.is_file() and exported["export"]["integrity"]["mode"] == "strict" and
         exported["export"]["integrity"]["state"] == "passed" and exported["export"]["integrity"]["missing"] == [] and
         all(states(exported)[k] in ("passed", "not applicable") for k in
             ("frames", "order", "timing", "pictures", "size", "sound", "subtitles", "chapters")) and
         {k for k, v in states(exported).items() if v not in ("passed", "not applicable")} <=
         (set() if full else {"scale", "memory"}),
         state=exported["state"], checks=states(exported), megabytes=target.stat().st_size >> 20)
    (_, ia), (b, ib) = probe(film), probe(target)
    late = max(abs(ia.time(i) - ib.time(i)) for i in range(len(ia))) if len(ia) == len(ib) else None
    mine, before = error_inside(target, truth, scenario, [12, 18, 23])  # All three overlays are in these.
    step(10, "counted again from outside: frames, their times, the sound, and the picture",
         len(ib) == len(ia) == N4K and late is not None and late < 1e-6 and sound(film) == sound(target) and
         len(sound(film)) > 10 and (b.width, b.height) == (3840, 2160) and mine < before,
         frames=len(ib), largest_time_difference_ms=None if late is None else round(late * 1000, 6),
         sound_packets=len(sound(target)), error_inside_before=before, error_inside_now=mine)
    part = A.out / "11 part.mp4"
    part.unlink(missing_ok=True)
    ranged = w.export(part, span=(12, 36))
    _, ip = probe(part)
    steady = max(abs((ip.time(i) - ip.time(0)) - (ia.time(12 + i) - ia.time(12))) for i in range(len(ip)))
    same = pictures(part, [0, 23])
    whole_pictures = pictures(target, [12, 35])
    close = max(float(np.abs(same[0].astype(int) - whole_pictures[12]).mean()),
                float(np.abs(same[23].astype(int) - whole_pictures[35]).mean()))
    step(11, "a part is exported: exactly its frames, at their distances", ranged.state == "done" and len(ip) == 24
         and steady < 1e-6 and close < 2.0, frames=len(ip), largest_time_difference_ms=round(steady * 1000, 6),
         difference_to_the_same_frames_of_the_whole=round(close, 3),
         checks=states(w.report(ranged, "11 report of the part")))
    taken, kept = sha(target), target.stat().st_mtime_ns
    second = w.export(target)  # The same name once more, and replacing was not agreed to.
    other = Path(second.reply.get("path", ""))
    step(22, "an export never takes the name of a file that is there", second.state == "done" and other != target
         and other.is_file() and sha(target) == taken and target.stat().st_mtime_ns == kept,
         asked_for=target.name, saved_as=other.name)
    s.dialogs.project_name = lambda: str(A.out / "healthy.cleanframe")
    d.key("Ctrl+S")
    d.until(lambda: not s.dirty and (A.out / "healthy.cleanframe").exists(), 20, "saving")
    w.close()


def cuts() -> None:
    from cleanframe.pipeline import store

    film = FILMS / "strong colours.mp4"
    scenario = scene("saturated_cuts", 48, 1080, 1920)
    w = Window()
    d, s = w.d, w.s
    d.open(film)
    w.paint(boxes(scenario)[0], "propainter")
    job = w.job(lambda: s.work.start("rest"))
    report = w.report(job, "07 report strong colours")
    found = report["reconstruction"]["scenes"]["cuts"]["listed"]
    step(7, "a video with cuts between strong colours is reconstructed, and its cuts are found", job.state == "done"
         and found == scenario.cuts, cuts_found=found, cuts_drawn=scenario.cuts, checks=states(report))
    names = [store.named(p) for p in Path(store.Library().root).rglob("*.run")]
    windows = sorted({(e.window.start, e.window.stop) for e in names})
    across = [w_ for w_ in windows for c in scenario.cuts if w_[0] < c < w_[1]]
    target = A.out / "08 strong colours.mp4"
    target.unlink(missing_ok=True)
    out = w.export(target)
    truth = FILMS / "strong colours (true picture).mp4"
    near = [c + k for c in scenario.cuts for k in (-1, 0)]
    got, real, other = pictures(target, near), pictures(truth, near), pictures(truth, [c - 1 for c in scenario.cuts]
                                                                               + scenario.cuts)
    mask = scenario.layers[0].paint
    leak = []
    for c in scenario.cuts:  # The first frame of a shot must look like its own shot, not like the one before.
        own = np.abs(got[c].astype(int) - real[c])[mask].mean()
        theirs = np.abs(got[c].astype(int) - other[c - 1])[mask].mean()
        leak.append((round(float(own), 1), round(float(theirs), 1)))
    step(8, "no run of frames reaches across a cut, and no shot shows in the next", not across and windows and
         states(report)["scenes"] == "passed" and out.state == "done" and all(own < theirs for own, theirs in leak),
         runs=windows, error_to_own_shot_and_to_the_shot_before=leak)
    d.shot(A.out / "08 strong colours.png")
    w.close()


def damaged() -> None:
    from cleanframe.media import probe
    from cleanframe.project import ExportSettings

    film = FILMS / "damaged.mp4"
    w = Window()
    d, s = w.d, w.s
    d.open(film)
    step(12, "a video with a damaged stretch is open", len(s.index) == 60, frames=len(s.index))
    target = A.out / "13 damaged.mp4"
    target.write_bytes(b"what was here before")
    refused = w.job(lambda: s.work.export(str(target), ExportSettings(), False, replace=True))
    refusal = w.report(refused, "13 report of the refusal")
    step(13, "a strict export is refused, names the frames and leaves the file that was there", refused.state ==
         "failed" and "could not be read" in refused.error and target.read_bytes() == b"what was here before" and
         refusal["state"] == "failed" and states(refusal)["job"] == "failed",
         said=refused.error, hint=refused.hint, report=refusal["state"])
    s.commands.run(f"queue.recover {refused.id}")  # The button of the message. It is the same job, done again.
    d.until(lambda: refused.state != "failed", 30, "the recovery")
    w.done(allow_failed=True)
    recovered = refused
    saved = Path(recovered.reply.get("path", ""))
    _, index = probe(saved) if saved.is_file() else (None, [])
    told = w.report(recovered, "15 report of the recovery")
    integrity = told["export"]["integrity"]
    step(14, "asked for, the export saves what can be read", recovered.state == "done" and 0 < len(index) < 60 and
         len(index) == integrity["written"] == 60 - integrity["missing_count"], frames=len(index), file=saved.name,
         said=recovered.reply.get("notes"))
    lost = {i for a, b in integrity["missing"] for i in range(a, b)}
    step(15, "its report is 'completed with warnings' and lists exactly what is missing", told["state"] ==
         "completed with warnings" and len(lost) == 60 - len(index) and integrity["mode"] == "recover"
         and states(told)["recovery"] == "completed with warnings", missing=integrity["missing"],
         written=integrity["written"], expected=integrity["expected"], checks=states(told))
    w.paint((40, 150, 280, 200), "sttn")
    job = w.job(lambda: s.work.start("rest"))
    stood = job.reply.get("summary", {}).get("stand_ins", [])
    told = w.report(job, "16 report with stand-ins")
    listed = told["reconstruction"]["areas"][0]
    step(16, "frames that stood in for unreadable ones are written down, each with the frame used", job.state ==
         "done" and len(stood) > 0 and all(0 < abs(e["requested"] - e["actual"]) <= 5 and e["requested"] in lost
                                           and e["actual"] not in lost for e in stood) and
         states(told)["input"] == "completed with warnings" and
         listed["frames_stood_in"] == len({e["requested"] for e in stood}),
         pairs=[(e["requested"], e["actual"]) for e in stood], check=states(told)["input"], state=told["state"])
    s.limit("strict_input", True)
    strict = w.job(lambda: s.work.start("rest"))
    step(16, "with 'Only from frames that can be read' the same is refused, and those results are not used",
         strict.state == "failed" and "cannot be read" in (strict.error + strict.hint), said=strict.error)
    w.close()


def queue() -> None:
    w = Window()
    d, s = w.d, w.s
    d.open(FILMS / "healthy small.mp4")
    w.paint((40, 150, 280, 200), "opencv")
    w.q.held = "Not now."  # So that the jobs wait, as they would behind a long one.
    from cleanframe.project import ExportSettings

    s.work.start("rest")
    s.work.export(str(A.out / "17 first.mp4"), ExportSettings(), True)
    s.work.export(str(A.out / "17 second.mp4"), ExportSettings(), True, span=(10, 30))
    d.settle()
    waiting = [(t.kind, t.state) for t in w.q.tasks]
    assert w.q.save()
    lists = {f.name: [t["kind"] for t in json.loads(f.read_text("utf-8"))["tasks"]]
             for f in (HOME / "queue").glob("*.json")}
    step(17, "three jobs wait in the queue, and are on disk", len(waiting) == 3 and
         all(state == "waiting" for _, state in waiting) and list(lists.values()) == [[k for k, _ in waiting]],
         jobs=waiting, on_disk=lists)
    d.shot(A.out / "17 queue.png")
    (A.out / "queue-before.json").write_text(json.dumps([t.id for t in w.q.tasks]), "utf-8")
    w.close()


def restore() -> None:
    from cleanframe.media import probe

    was = json.loads((A.out / "queue-before.json").read_text("utf-8"))
    w = Window()
    d, s = w.d, w.s
    back = [(t.id, t.kind, t.state) for t in w.q.tasks]
    step(18, "after closing and starting again the three jobs are back, and nothing started by itself",
         [i for i, _, _ in back] == was and w.q.running() is None, jobs=back, held=w.q.held)
    d.shot(A.out / "18 queue restored.png")
    s.commands.run("queue.continue")
    w.done()
    ended = [(t.kind, t.state) for t in w.q.tasks]
    first, second = A.out / "17 first.mp4", A.out / "17 second.mp4"
    step(18, "'Go on' runs them to the end", all(state == "done" for _, state in ended) and first.is_file() and
         len(probe(first)[1]) == 60 and len(probe(second)[1]) == 20, jobs=ended)
    w.close()
    # Two windows that start in the same instant while a third one's list lies abandoned: real processes, held back
    # at a barrier until both are ready. This is the check of the audit finding CF-04.
    done = subprocess.run([sys.executable, str(ROOT / "tools" / "audit_repro.py"), "cf04"], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=300,
                          env={k: v for k, v in os.environ.items() if k != "CLEANFRAME_KEEP_OUT_REPORT"})
    lines = [x.strip() for x in done.stdout.splitlines() if "window has" in x]
    step(19, "two windows starting together: each abandoned job is taken over by exactly one", done.returncode == 0
         and "\n  ok" in done.stdout and len(lines) == 2, said=lines)


def failure() -> None:
    """A data folder in which the queue's folder cannot be made: a file has its name."""
    block = HOME / "queue"
    if block.is_dir():
        import shutil

        shutil.rmtree(block)
    block.write_text("in the way", "utf-8")
    w = Window()
    d, s = w.d, w.s
    d.open(FILMS / "healthy small.mp4")
    w.paint((40, 150, 280, 200), "opencv")
    w.q.held = "Not now."
    s.work.start("rest")
    d.settle()
    w.q.save()
    d.settle()
    p = dict(s.work.persist)
    s.commands.run("queue")
    d.settle()
    d.shot(A.out / "20 queue not saved.png")
    step(20, "a queue that cannot be saved says so, and the work is not blocked", p["state"] == "never" and
         "cannot be saved" in p["text"] and d.find("queue unsaved").property("visible") and
         len(w.q.tasks) == 1 and block.is_file(), said=p["text"], short=p["short"])
    block.unlink()
    s.commands.run("queue.save")
    d.settle()
    p = dict(s.work.persist)
    lists = [len(json.loads(f.read_text("utf-8"))["tasks"]) for f in block.glob("*.json")] if block.is_dir() else []
    step(21, "once the obstacle is gone, trying again saves the queue and the warning ends", p["text"] == "" and
         lists == [1] and not d.there("queue unsaved note"), jobs_on_disk=lists, said=s.notices[-1]["text"])
    w.q.held = ""
    w.q.release()
    w.done()
    step(21, "and the job that waited meanwhile runs", [t.state for t in w.q.tasks] == ["done"])
    w.close()


# -- what the version before made
def old() -> None:
    """Runs with the audited source (CLEANFRAME_SOURCE): a project and finished results as that version makes them,
    in the data folder that this version is given afterwards."""
    import cleanframe
    from cleanframe.masks import MaskDocument, RefineSettings
    from cleanframe.media import probe
    from cleanframe.pipeline.reconstruct import Engines, Job
    from cleanframe.project import ExportSettings, ProcessSettings, Project

    assert Path(cleanframe.__file__).resolve().is_relative_to(A.old), cleanframe.__file__
    film = FILMS / "from the version before.mp4"
    info, index = probe(film)
    doc = MaskDocument(info.width, info.height, len(index))
    for k, paint in enumerate(np.load(FILMS / "before paint.npy")):
        if k:
            doc.add_layer(record=False)
        doc.layer.name = AREAS[k]
        doc.layer.bitmap = np.where(paint, 255, 0).astype(np.uint8)
        doc.layer.touch()
    project = Project(info.identity(), (info.width, info.height), doc, RefineSettings.for_height(info.height),
                      ProcessSettings(backend="lama"), ExportSettings())
    project.save(A.out / "before.cleanframe")
    engines = Engines()
    done = Job(project, info, index, engines, lambda *a, **k: None).run([(0, len(index))])
    engines.unload()
    print("VERSION", cleanframe.__version__, "from", Path(cleanframe.__file__).parent, flush=True)
    print("MADE", done.frames_rendered, "frames in", len(run_files()), "files", flush=True)
    assert done.frames_rendered == 3 * 48, done.frames_rendered


def compatible() -> None:
    """Steps 24 and 26, at the end of ``check``'s window."""
    project = A.out / "before.cleanframe"
    if not A.old or not project.exists():
        why = "no --old folder was given" if not A.old else "the version before made no project"
        step(24, "a project of the version before opens", NOT_PERFORMED, why=why)
        step(26, "results of the version before are used again", NOT_PERFORMED, why=why)
        return
    w = Window()
    d, s = w.d, w.s
    files = run_files()
    d.open(project)
    doc = s.edit.document
    step(24, "a project saved by the version before opens, with its areas", s.project_path == project and
         len(doc.layers) == 3 and all(not x.is_empty() for x in doc.layers) and
         doc.settings_of(doc.layers[0]).backend == "lama", areas=[x.name for x in doc.layers],
         made_by=(A.out / "old-version.txt").read_text("utf-8").strip())
    target = A.out / "26 from results of the version before.mp4"
    target.unlink(missing_ok=True)
    out = w.export(target)
    made = out.reply.get("summary", {}) or {}
    report = w.report(out, "26 report with results of the version before")
    area = (report.get("reconstruction") or {"areas": [{}]})["areas"][0]
    step(26, "its finished results are used as they are: nothing is made again, no file is touched",
         out.state == "done" and run_files() == files and len(files) > 0 and made.get("frames_rendered", 0) == 0,
         files=len(files), frames_made_again=made.get("frames_rendered", 0), export=report["state"],
         what_the_report_says_about_them=area.get("runs_without_record"), checks=states(report))
    w.close()


def packaged() -> None:
    from cleanframe.media import probe

    if not A.app or not (A.app / "CleanFrameWorker.exe").is_file():
        step(25, "the packaged preview runs by itself", NOT_PERFORMED, why="no --app folder with CleanFrameWorker.exe")
        return
    worker = A.app / "CleanFrameWorker.exe"
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}  # Nothing of the source checkout.

    def run(*args) -> subprocess.CompletedProcess:
        return subprocess.run([str(worker), *map(str, args)], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=900, env=env, cwd=str(A.app))

    version = run("--version").stdout.strip()
    whole, short = A.out / "25 packaged.mp4", A.out / "25 packaged damaged.mp4"
    for f in (whole, short):
        f.unlink(missing_ok=True)
    good = run("clean", FILMS / "healthy small.mp4", whole, "--rect", "40,150,240,50", "--engine", "opencv")
    strict = run("clean", FILMS / "damaged.mp4", short, "--rect", "40,150,240,50", "--engine", "opencv")
    refused = strict.returncode != 0 and not short.exists()
    recover = run("clean", FILMS / "damaged.mp4", short, "--rect", "40,150,240,50", "--engine", "opencv",
                  "--recover")
    frames = len(probe(short)[1]) if short.is_file() else 0
    step(25, "the packaged preview, without the source: a strict export, a refusal, a recovery",
         __import__("cleanframe").__version__ in version and good.returncode == 0 and len(probe(whole)[1]) == 60 and
         refused and
         recover.returncode == 0 and frames == 52, version=version, app=str(A.app),
         refusal=[x for x in (strict.stdout + strict.stderr).splitlines() if "could not be read" in x][:1],
         frames_recovered=frames)


def check() -> None:
    compatible()
    changed = isolated.PICTURE.changes()
    homes = [str(p) for p in isolated.real_homes()]
    step(23, "the real CleanFrame data of this computer is as it was", changed == [], protected=homes,
         changed=changed, note="also compared when each part ended; a difference ends a part with exit code 3")
    if A.tests and A.tests.is_file():
        last = [x for x in A.tests.read_text("utf-8", errors="replace").splitlines() if "passed" in x][-1:]
        text = last[0] if last else ""
        step(27, "every regression suite ran to its end", bool(last) and " failed" not in text and "error" not in
             text and "0 parts with problems" in text, said=text, file=str(A.tests))
    else:
        step(27, "every regression suite ran to its end", NOT_PERFORMED, why="no --tests file was given")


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
        if part == "old" and not A.old:
            continue
        print(f"STEP {n}/{len(PARTS)} {part}", flush=True)
        command = [sys.executable, "-u", __file__, part, "--out", str(A.out)]
        for name in ("old", "app", "tests"):
            if getattr(A, name):
                command += [f"--{name}", str(getattr(A, name))]
        env = dict(os.environ, PYTHONUTF8="1")
        if part == "old":
            env["CLEANFRAME_SOURCE"] = str(A.old)
        done = subprocess.run(command, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
        codes[part] = done.returncode
        shown = [x for x in done.stdout.splitlines() if x[:13].strip() in ("ok", "WRONG", NOT_PERFORMED)]
        print("\n".join(shown), flush=True)
        log.write(f"=== {part}: exit {done.returncode}\n{done.stdout}\n{done.stderr[-6000:]}\n")
        log.flush()
        if part == "old" and done.returncode == 0:
            (A.out / "old-version.txt").write_text(next((x for x in done.stdout.splitlines()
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
        {"step": n, "what": "never reached", "state": "WRONG"} for n in range(1, 28) if n not in numbers]
    left = [s for s in steps if s["state"] == NOT_PERFORMED]
    lines = ["# Acceptance walkthrough of phase 1.4D", "", time.strftime("%Y-%m-%d %H:%M"), "",
             f"{len({s['step'] for s in steps if s['state'] == 'ok'} - {s['step'] for s in wrong + left})} of 27 "
             f"steps shown, {len({s['step'] for s in wrong})} wrong or never reached, "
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
    {"films": films, "old": old, "healthy": healthy, "cuts": cuts, "damaged": damaged, "queue": queue,
     "restore": restore, "failure": failure, "packaged": packaged, "check": check}[A.part]()
