"""Times what phase 1.4D touched, with this source or another version's: scene examination, the queue on disk, reports.

    python tools/measure_integrity.py OUT.json [scenes,queue,report,memory]
    CLEANFRAME_SOURCE=<other copy>/src python tools/measure_integrity.py OLD.json

Each number is the median of several runs, with the fastest and the slowest beside it, so that noise can be told from
a difference. What a version does not have is listed as "not in this version". Everything else that phase 1.4D could
have slowed down (starting, playing, jumping, exporting, the engines) is measured by ``tools/measure.py`` and
``experiments/frontend/tools/bench.py``.
"""

from __future__ import annotations

import json
import statistics
import sys
import tempfile
import time
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import isolated  # noqa: E402

HOME = isolated.enter(models=True)  # The installed models, for reading only.

import numpy as np  # noqa: E402

import cleanframe  # noqa: E402
from cleanframe.evaluation import synth  # noqa: E402
from cleanframe.media import probe  # noqa: E402
from cleanframe.media.reader import FrameReader  # noqa: E402


def timed(work, runs: int) -> dict:
    took = []
    for _ in range(runs):
        began = time.perf_counter()
        work()
        took.append((time.perf_counter() - began) * 1000)
    return {"median_ms": round(statistics.median(took), 3), "fastest_ms": round(min(took), 3),
            "slowest_ms": round(max(took), 3), "runs": runs}


def scenes(folder: Path) -> dict:
    from cleanframe.pipeline import scenes as s

    film = synth.write_frames(folder / "film.mp4", synth.animation(360, 720, 1280, cut=180))
    info, index = probe(film)

    def examine() -> None:
        reader = FrameReader(info, index)
        try:
            assert sum(1 for _ in s.walk(reader, 0, len(index))) == len(index)
        finally:
            reader.close()

    rng = np.random.default_rng(0)
    a, b = (rng.integers(0, 180, (36, 64, 3)).astype(np.int16) for _ in "ab")
    return {"examining_360_frames_720p": timed(examine, 5),
            "one_comparison_x1000": timed(lambda: [s.difference(a, b) for _ in range(1000)], 9)}


def queue(folder: Path) -> dict:
    from cleanframe.desk.keep import Keep

    tasks = [{"id": f"{n:08x}", "kind": "export", "state": "waiting", "title": f"Export “film {n}.mp4”",
              "video": f"C:/videos/film {n}.mp4", "target": f"C:/out/film {n}.mp4", "ranges": [[0, 1000 + n]],
              "names": ["Area 1", "Area 2"], "engines": ["propainter", "lama"], "source": {"size": 10**9 + n}}
             for n in range(60)]
    keep = Keep(folder / "saving")
    saving = timed(lambda: keep.save(tasks), 40)
    count = iter(range(1000))

    def restore() -> None:
        place = folder / f"restore-{next(count)}"
        left = Keep(place)
        assert left.save(tasks, closed=True) is not False
        if hasattr(left, "release"):
            left.release()
        found = Keep(place).load()
        assert len(found[0]) == 60, len(found[0])

    return {"saving_60_jobs": saving, "saving_and_restoring_60_jobs_in_a_new_window": timed(restore, 20)}


def report(folder: Path) -> dict:
    try:
        from cleanframe.desk import report as reporting
        from cleanframe.pipeline import diagnostics
    except ImportError:
        return {"not in this version": "there are no reports"}
    from cleanframe.desk.queue import DONE, Task
    from cleanframe.evaluation import regression as R
    from cleanframe.evaluation.scenarios import SCENARIOS
    from cleanframe.pipeline.reconstruct import Engines, Job

    made = R.write(SCENARIOS["several_areas"](120, 720, 1280), folder / "report")
    project = R.project_for(made, "opencv")
    began = time.perf_counter()
    job = Job(project, made.info, made.index, Engines(), R.quiet)
    job.run([(0, 120)])
    worked = (time.perf_counter() - began) * 1000
    every = [(0, 120)]
    collected = diagnostics.collect("reconstruct", made.info, made.index, every, job=job, summary=job.summary)
    task = Task("render", "Render", "p", "film.mp4", names=[x.name for x in made.scenario.layers],
                engines=["opencv"], ranges=every, state=DONE,
                reply={"summary": asdict(job.summary), "diagnostics": collected})
    shown = reporting.make(task)
    return {"the_job_itself_ms": round(worked, 1), "areas": len(made.scenario.layers),
            "collecting_what_the_job_did": timed(lambda: diagnostics.collect(
                "reconstruct", made.info, made.index, every, job=job, summary=job.summary), 20),
            "making_the_report_from_it": timed(lambda: reporting.text(reporting.make(task)), 20),
            "size_with_the_job_bytes": len(json.dumps(collected)),
            "size_as_text_bytes": len(reporting.text(shown).encode()),
            "size_as_json_bytes": len(reporting.as_json(shown).encode())}


def memory(folder: Path) -> dict:
    """The most memory a reconstruction and its export need, in this process and on the graphics card. 48 frames
    in 1080p with a band across the lower part, once per engine. Only what both versions can do is used."""
    import threading

    import psutil

    from cleanframe.masks import MaskDocument, RefineSettings
    from cleanframe.pipeline.composite import Compositor
    from cleanframe.pipeline.export import export
    from cleanframe.pipeline.reconstruct import Engines, Job
    from cleanframe.project import ExportSettings, ProcessSettings, Project

    try:
        import torch
    except ImportError:
        return {"not performed": "PyTorch is not installed"}
    if not torch.cuda.is_available():
        return {"not performed": "no graphics card that PyTorch can use"}
    frames = synth.moving_camera(48, 1080, 1920, seed=3)
    frames[:, 860:960, 400:1500] = 235
    film = synth.write_video(folder / "film.mp4", frames, fps=24, options={"crf": "14", "g": "24"})
    info, index = probe(film)
    me, gb, found = psutil.Process(), 1024 ** 3, {"card": torch.cuda.get_device_name(0)}
    for engine in ("lama", "sttn", "propainter"):
        doc = MaskDocument(info.width, info.height, len(index))
        doc.layer.bitmap[860:960, 400:1500] = 255
        doc.layer.touch()
        project = Project(info.identity(), (info.width, info.height), doc, RefineSettings.for_height(info.height),
                          ProcessSettings(backend=engine), ExportSettings())
        engines, most, stop = Engines(), [me.memory_info().rss], threading.Event()

        def watch(most=most, stop=stop) -> None:
            while not stop.wait(0.05):
                most[0] = max(most[0], me.memory_info().rss)

        torch.cuda.empty_cache()
        torch.cuda.reset_peak_memory_stats()
        before = me.memory_info().rss
        watcher = threading.Thread(target=watch, daemon=True)
        watcher.start()
        try:
            began = time.perf_counter()
            job = Job(project, info, index, engines, lambda *a, **k: None)
            done = job.run([(0, len(index))])
            rebuilt = time.perf_counter() - began
            began = time.perf_counter()
            saved = export(info, index, Compositor(job.found.pieces, strict=True), folder / f"{engine}.mp4",
                           project.export, lambda *a, **k: None, replace=True)
            written = time.perf_counter() - began
        finally:
            stop.set()
            watcher.join()
            engines.unload()
        found[engine] = {
            "frames_made": done.frames_rendered, "scale": done.scale, "reconstruction_s": round(rebuilt, 2),
            "export_s": round(written, 2), "frames_exported": saved.frames,
            "process_memory_before_gb": round(before / gb, 2), "process_memory_peak_gb": round(most[0] / gb, 2),
            "graphics_memory_peak_gb": round(torch.cuda.max_memory_allocated() / gb, 2),
            "graphics_memory_reserved_peak_gb": round(torch.cuda.max_memory_reserved() / gb, 2)}
    return found


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    found = {"version": cleanframe.__version__, "source": str(isolated.SOURCE)}
    wanted = sys.argv[2].split(",") if len(sys.argv) > 2 else None
    for part in (scenes, queue, report, memory):
        with tempfile.TemporaryDirectory(prefix="cleanframe-measure-", ignore_cleanup_errors=True) as folder:
            if wanted and part.__name__ not in wanted:
                continue
            print(f"STEP {part.__name__}", flush=True)
            found[part.__name__] = part(Path(folder))
            print(json.dumps(found[part.__name__], indent=1), flush=True)
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(found, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
