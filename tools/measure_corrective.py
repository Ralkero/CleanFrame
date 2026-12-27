"""Times what phase 1.4D.1 touched, with this source or the audited version's, and what each needed of memory.

    python tools/measure_corrective.py OUT.json [cache,queue,export,report,memory] [--film 4K.mp4] [--damaged FILE]
    CLEANFRAME_SOURCE=<audited copy>/src python tools/measure_corrective.py OLD.json ... [--queues FOLDER]

    cache    looking up finished results the usual way and the strict way, showing a finished frame, quick checks
    queue    saving with 1 and with 60 jobs, adding a job, taking over what a window that ended left behind,
             and (``--queues``: lists the audited version left) taking over lists of the format before
    export   a 4K video, all of it and a part of it, and how much of that was the check of the new file
    report   making a report, and writing one whose lists are longer than the report shows
    memory   the most memory and graphics memory during an AI job (the only part that uses the graphics card)

Each number is the median of several runs with the fastest and the slowest beside it, so that noise can be told from
a difference. What a version does not have is listed as "not in this version". Starting, opening a video, stepping and
jumping are measured by ``experiments/frontend/tools/bench.py``, in the window.

Run under the audited source with ``--queues FOLDER``, the part ``queue`` also leaves lists in FOLDER as that version
writes them. The run with this source reads them from there: that is the migration.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import isolated  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
HOME = isolated.enter(models=True)  # The installed models, for reading only.

import cleanframe  # noqa: E402
from cleanframe.media import probe  # noqa: E402

JOBS = 60
NOT = "not in this version"


def timed(work, runs: int, before=lambda: None) -> dict:
    took = []
    for _ in range(runs):
        before()
        began = time.perf_counter()
        work()
        took.append((time.perf_counter() - began) * 1000)
    return {"median_ms": round(statistics.median(took), 3), "fastest_ms": round(min(took), 3),
            "slowest_ms": round(max(took), 3), "runs": runs}


def project_of(film: Path, engine: str, strict: bool = False):
    """A project with one area, as a person would drag it over the lower part of the picture."""
    from cleanframe.masks import MaskDocument, RefineSettings
    from cleanframe.project import ProcessSettings, Project

    info, index = probe(film)
    k = info.height / 1080
    doc = MaskDocument(info.width, info.height, len(index))
    doc.rectangle(470 * k, 870 * k, 1450 * k, 950 * k)
    doc.defaults = replace(doc.defaults, backend=engine, expand=1, feather=1)
    made = Project(info.identity(), (info.width, info.height), doc, refine=RefineSettings(1, 1),
                   process=ProcessSettings(backend=engine, strict_input=strict))
    return made, info, index


def quiet(*_a, **_k) -> None:
    pass


def look(project, info, n: int):
    """What the window and the engine both do before anything else: which finished results count."""
    from cleanframe.pipeline.resolve import Resolution
    from cleanframe.pipeline.shape import ShapeCache
    from cleanframe.pipeline.store import Library

    try:
        from cleanframe.pipeline.resolve import policy
    except ImportError:  # The audited version.
        def policy(process):
            return {"strict": process.strict_input}
    return Resolution(project.document, project.defaults(), n, info.fingerprint, Library(), ShapeCache(),
                      **policy(project.process))


def cache(folder: Path, a) -> dict:
    from cleanframe.media.reader import FrameReader
    from cleanframe.pipeline.composite import Compositor
    from cleanframe.pipeline.reconstruct import Engines, Job

    film = folder / "film.mp4"
    shutil.copy2(a.small, film)
    project, info, index = project_of(film, "opencv")
    n = min(len(index), 240)
    began = time.perf_counter()
    Job(project, info, index, Engines(), quiet).run([(0, n)])
    out = {"frames": n, "size": f"{info.width}x{info.height}",
           "making_the_results_ms": round((time.perf_counter() - began) * 1000, 1)}
    strict = replace(project, process=replace(project.process, strict_input=True))
    out["which_results_count"] = timed(lambda: look(project, info, len(index)), 40)
    out["which_results_count_strict"] = timed(lambda: look(strict, info, len(index)), 40)
    found = look(project, info, len(index))
    compositor = Compositor(found.pieces)
    with FrameReader(film, index) as reader:
        frames = {i: reader.frame(i, exact=True) for i in range(0, n, max(1, n // 24))}
    out["showing_a_finished_frame"] = timed(lambda: [compositor.apply(f, i) for i, f in frames.items()], 15)
    out["showing_a_finished_frame"]["frames_each_run"] = len(frames)
    places = iter(range(n + 5, len(index), 7))  # Frames that nothing is finished for.

    def check() -> None:
        at = next(places)
        Job(project, info, index, Engines(), quiet).run([(at, at + 1)], quick=True)

    out["quick_check_of_one_frame"] = timed(check, 12)
    return out


TASKS = """
import json, os, sys
from pathlib import Path
sys.path.insert(0, {tools!r})
import isolated
isolated.enter()
from PySide6.QtCore import QCoreApplication
app = QCoreApplication([])
from cleanframe.desk.keep import Keep
from cleanframe.desk.queue import Queue, Task
from cleanframe.project import Project
project = Project.load(Path({project!r}))
for folder in {folders!r}:
    q = Queue(None, Path(folder + "-window"), Keep(Path(folder)))
    q.held = "Not now."
    for n in range({jobs}):
        q.add(Task("export", f"Export film {{n}}", project.id, "film.mp4", ranges=[(0, 100 + n)],
                   target=str(Path(folder).parent / f"out {{n}}.mp4")), project)
    assert q.save() is not False
os._exit(0)  # Without a word, as a window that crashed: nothing is closed, and the system gives the locks back.
"""


def left_behind(folders: list[Path], project_file: Path, jobs: int = JOBS) -> None:
    """Queues that a window which ended without a word left behind, each in a folder of its own. Made by a process
    of its own, with the same source as this one."""
    code = TASKS.format(tools=str(ROOT / "tools"), project=str(project_file), folders=[str(f) for f in folders],
                        jobs=jobs)
    done = subprocess.run([sys.executable, "-c", code], env=dict(os.environ), capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-2000:]
    for f in folders:
        assert any(f.glob("*.json")), f"no list in {f}"


def queue(folder: Path, a) -> dict:
    from PySide6.QtCore import QCoreApplication

    from cleanframe.desk.keep import Keep
    from cleanframe.desk.queue import Queue, Task

    app = QCoreApplication.instance() or QCoreApplication([])  # noqa: F841
    film = folder / "film.mp4"
    shutil.copy2(a.small, film)
    project, _info, _index = project_of(film, "opencv")
    project_file = folder / "film.cleanframe"
    project.save(project_file)
    out = {"project_copy_bytes": project_file.stat().st_size}

    def task(n: int):
        return Task("export", f"Export film {n}", project.id, "film.mp4", ranges=[(0, 100 + n)],
                    target=str(folder / f"out {n}.mp4"))

    for jobs in (1, JOBS):
        q = Queue(None, folder / f"window {jobs}", Keep(folder / f"queue {jobs}"))
        q.held = "Not now."
        for n in range(jobs):
            q.add(task(n), project)
        assert q.save() is not False
        out[f"saving_the_list_with_{jobs}"] = timed(q.save, 40)
        count = iter(range(1000, 2000))

        def add(q=q, count=count) -> None:
            q.add(task(next(count)), project)
            assert q.save() is not False

        if jobs == 1:
            out["adding_a_job_with_its_copy_of_the_project"] = timed(add, 20)
        q.close()

    def take_over(places):
        def go() -> None:
            place = next(places)
            q = Queue(None, place.with_name(place.name + "-new window"), Keep(place))
            q.held = "Not now."
            back = q.restored()
            assert len(back) == JOBS, (len(back), q.notes)
            q.close()
        return go

    mine = [folder / f"left {k}" for k in range(8)]
    left_behind(mine, project_file)
    out[f"taking_over_{JOBS}_jobs_after_a_crash"] = timed(take_over(iter(mine)), len(mine))
    if a.queues and os.environ.get("CLEANFRAME_SOURCE"):  # The audited version leaves lists for the other run.
        if a.queues.exists():
            shutil.rmtree(a.queues)
        theirs = [a.queues / f"left {k}" for k in range(8)]
        a.queues.mkdir(parents=True)
        shutil.copy2(film, a.queues / "film.mp4")
        left_behind(theirs, project_file)
        out["lists_left_for_the_other_run"] = len(theirs)
    elif a.queues and a.queues.is_dir():
        theirs = []
        for k, made in enumerate(sorted(p for p in a.queues.iterdir() if p.is_dir() and "-window" not in p.name)):
            theirs.append(shutil.copytree(made, folder / f"theirs {k}"))
        formats = {json.loads(next(t.glob("*.json")).read_text("utf-8")).get("format") for t in theirs}
        out[f"taking_over_{JOBS}_jobs_in_the_format_before"] = {**timed(take_over(iter(theirs)), len(theirs)),
                                                                 "format_of_the_lists": sorted(formats)}
    else:
        out[f"taking_over_{JOBS}_jobs_in_the_format_before"] = NOT if os.environ.get("CLEANFRAME_SOURCE") else \
            "not measured: no lists of the audited version were given (--queues)"
    return out


def export(folder: Path, a) -> dict:
    import psutil

    from cleanframe.evaluation.regression import Peak
    from cleanframe.pipeline import export as exporter
    from cleanframe.pipeline.composite import Compositor
    from cleanframe.pipeline.reconstruct import Engines, Job
    from cleanframe.project import ExportSettings

    film = folder / "film.mp4"
    shutil.copy2(a.film, film)
    project, info, index = project_of(film, "opencv")
    n = len(index)
    Job(project, info, index, Engines(), quiet).run([(0, n)])
    out = {"frames": n, "size": f"{info.width}x{info.height}", "codec": info.codec if hasattr(info, "codec") else ""}

    def once(name: str, span=None) -> dict:
        compositor = Compositor(look(project, info, n).pieces, strict=True)
        marks = {}

        def report(text: str, fraction: float) -> None:
            if text == "Checking the result" and "check" not in marks:
                marks["check"] = time.perf_counter()

        target = folder / f"{name}.mp4"
        with Peak() as peak:
            began = time.perf_counter()
            result = exporter.export(info, index, compositor, target, ExportSettings(), report, span)
            ended = time.perf_counter()
        size = Path(result.path).stat().st_size
        Path(result.path).unlink()
        return {"seconds": round(ended - began, 2), "of_which_checking_and_naming_s": round(ended - marks["check"], 2),
                "frames": result.frames, "mb": round(size / 1e6, 1), "peak_memory_mb": round(peak.ram / 2**20)}

    for name, span in (("the whole video", None), ("a quarter of it", (n // 4, n // 2))):
        runs = [once(f"{name} {k}", span) for k in range(3)]
        out[name] = {"seconds": sorted(r["seconds"] for r in runs),
                     "of_which_checking_and_naming_s": sorted(r["of_which_checking_and_naming_s"] for r in runs),
                     "frames": runs[0]["frames"], "mb": runs[0]["mb"],
                     "peak_memory_mb": max(r["peak_memory_mb"] for r in runs)}
    out["memory_of_this_process_at_the_end_mb"] = round(psutil.Process().memory_info().rss / 2**20)
    return out


def report(folder: Path, a) -> dict:
    from cleanframe.desk import report as reporting
    from cleanframe.desk.queue import DONE, Task
    from cleanframe.pipeline import diagnostics
    from cleanframe.pipeline.reconstruct import Engines, Job

    film = folder / "damaged.mp4"
    shutil.copy2(a.damaged, film)
    project, info, index = project_of(film, "opencv")
    every = [(0, len(index))]
    job = Job(project, info, index, Engines(), quiet)
    job.run(every)
    stood = len(getattr(job.summary, "stand_ins", []) or [])
    collected = diagnostics.collect("reconstruct", info, index, every, job=job, summary=job.summary)
    task = Task("render", "Render", "p", "damaged.mp4", names=["Area 1"], engines=["opencv"], ranges=every,
                state=DONE, reply={"summary": asdict(job.summary), "diagnostics": collected})
    out = {"frames": len(index), "frames_that_another_stood_in_for": stood,
           "collecting_what_the_job_did": timed(lambda: diagnostics.collect(
               "reconstruct", info, index, every, job=job, summary=job.summary), 20),
           "making_the_report": timed(lambda: reporting.make(task), 30),
           "the_report_as_text": timed(lambda: reporting.text(reporting.make(task)), 30),
           "the_report_as_json": timed(lambda: reporting.as_json(reporting.make(task)), 30),
           "size_as_text_bytes": len(reporting.text(reporting.make(task)).encode()),
           "size_as_json_bytes": len(reporting.as_json(reporting.make(task)).encode())}
    import inspect

    if "records" not in inspect.signature(diagnostics.collect).parameters:
        out["writing_the_uncut_lists_with_the_job"] = NOT
        return out
    # As the engine does it when the job ends: every list that the report cuts off goes whole into a file beside
    # the list of jobs, and the report that is saved as data reads it from there.
    records = folder / "0a0b0c0d.records"

    def collect() -> dict:
        return diagnostics.collect("reconstruct", info, index, every, job=job, summary=job.summary, records=records)

    out["collecting_and_writing_the_uncut_lists"] = timed(collect, 20)
    task.reply["diagnostics"] = collect()
    shown = reporting.make(task)
    out["lists_cut_off_in_the_report"] = len(reporting.cut_lists(shown))
    out["uncut_lists_bytes"] = records.stat().st_size if records.is_file() else 0
    out["the_report_as_json_with_the_uncut_lists"] = timed(lambda: reporting.as_json(reporting.make(task)), 30)
    out["size_as_json_with_them_bytes"] = len(reporting.as_json(reporting.make(task)).encode())
    return out


def memory(folder: Path, a) -> dict:
    """The most this process held, in memory and on the graphics card, during one AI job. Graphics memory is what
    PyTorch says it allocated and reserved, so it is this process's alone."""
    from cleanframe.evaluation.regression import Peak
    from cleanframe.pipeline.reconstruct import Engines, Job

    out = {}
    for name, source, engine, n in (("1080p", a.small, "sttn", 48), ("4K", a.film, "propainter", 24)):
        film = folder / f"{name}.mp4"
        shutil.copy2(source, film)
        project, info, index = project_of(film, engine)
        engines = Engines()
        with Peak() as peak:
            job = Job(project, info, index, engines, quiet)
            job.run([(0, n)])
        s = job.summary
        out[f"{engine} {name}"] = {
            "frames": s.frames_rendered, "seconds": round(peak.seconds, 1), "scale": getattr(s, "scale", None),
            "device": getattr(s, "device", None), "failed_calls": getattr(s, "failed_calls", None),
            "peak_memory_mb": round(peak.ram / 2**20),
            "peak_graphics_memory_allocated_gb": None if peak.vram is None else round(peak.vram, 2),
            "peak_graphics_memory_reserved_gb": None if peak.reserved is None else round(peak.reserved, 2)}
        engines.close() if hasattr(engines, "close") else None
    return out


PARTS = {"cache": cache, "queue": queue, "export": export, "report": report, "memory": memory}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("out", type=Path)
    parser.add_argument("parts", nargs="?", default=",".join(PARTS))
    parser.add_argument("--film", type=Path, default=ROOT / "build" / "p14" / "media" / "4k24.mp4")
    parser.add_argument("--small", type=Path, default=ROOT / "build" / "p14" / "media" / "1080p24.mp4")
    parser.add_argument("--damaged", type=Path,
                        default=ROOT / "build" / "p14d1" / "walk" / "films" / "damaged long.mp4")
    parser.add_argument("--queues", type=lambda p: Path(p).resolve())
    a = parser.parse_args()
    wanted = a.parts.split(",")
    found = {"version": cleanframe.__version__, "source": str(isolated.SOURCE.relative_to(ROOT))
             if isolated.SOURCE.is_relative_to(ROOT) else isolated.SOURCE.name, "when": time.strftime("%Y-%m-%d %H:%M")}
    for n, name in enumerate(wanted):
        print(f"STEP {n + 1}/{len(wanted)} {name}", flush=True)
        with tempfile.TemporaryDirectory(prefix="cleanframe-measure-", ignore_cleanup_errors=True) as folder:
            found[name] = PARTS[name](Path(folder), a)
        print(json.dumps(found[name], indent=1), flush=True)
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(found, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
