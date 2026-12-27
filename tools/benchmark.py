"""Measure CleanFrame on this computer. Every number in BENCHMARKS.md comes from here.

    python tools/benchmark.py OUT_FOLDER [--footage FRAMES_FOLDER ...] [--only quality,resolution,encoders,cpu]

``--footage`` folders hold numbered pictures of real video without text; a caption is added, removed again, and the
result compared with the real thing. Results are appended to OUT_FOLDER/results.jsonl.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import isolated  # noqa: E402

isolated.enter(Path(sys.argv[1]) / "home" if len(sys.argv) > 1 and sys.argv[1][:1] != "-" else None, models=True)

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import psutil  # noqa: E402

from cleanframe.hardware import memory_budget, prepare_gpu_environment  # noqa: E402

prepare_gpu_environment()

import torch  # noqa: E402

from cleanframe.backends import create  # noqa: E402
from cleanframe.evaluation import metrics, synth  # noqa: E402
from cleanframe.masks import MaskDocument, RefineSettings  # noqa: E402
from cleanframe.media import probe  # noqa: E402
from cleanframe.media.writer import ENCODERS, supports  # noqa: E402
from cleanframe.pipeline.composite import Compositor  # noqa: E402
from cleanframe.pipeline.export import export  # noqa: E402
from cleanframe.pipeline.plan import crop_rects  # noqa: E402
from cleanframe.pipeline.reconstruct import Engines, Job  # noqa: E402
from cleanframe.project import ExportSettings, ProcessSettings, Project  # noqa: E402

ENGINES = ("opencv", "lama", "sttn", "propainter")
SIZES = {"720p": (720, 1280), "1080p": (1080, 1920), "1440p": (1440, 2560), "2160p": (2160, 3840)}
GB = 1 << 30


def quiet(*_args) -> None:
    pass


class Peak:
    """Highest memory use while a block runs."""

    def __enter__(self):
        self.ram, self._stop = 0, threading.Event()
        torch.cuda.empty_cache()
        torch.cuda.reset_peak_memory_stats()
        self._thread = threading.Thread(target=self._watch, daemon=True)
        self._thread.start()
        self.started = time.perf_counter()
        return self

    def _watch(self) -> None:
        me = psutil.Process()
        while not self._stop.wait(0.05):
            self.ram = max(self.ram, me.memory_info().rss)

    def __exit__(self, *_exc) -> None:
        self.seconds = round(time.perf_counter() - self.started, 2)
        self._stop.set()
        self._thread.join()
        self.vram = torch.cuda.max_memory_allocated() / GB
        self.reserved = torch.cuda.max_memory_reserved() / GB

    def numbers(self) -> dict:
        return {"seconds": self.seconds, "vram_gb": round(self.vram, 2), "vram_reserved_gb": round(self.reserved, 2),
                "ram_gb": round(self.ram / GB, 2)}


class Bench:
    def __init__(self, out: Path, steps: int) -> None:
        self.out, self.steps, self.done = out, steps, 0

    def step(self, text: str) -> None:
        print(f"STEP {self.done}/{self.steps} {text}", flush=True)
        self.done += 1

    def record(self, **row) -> None:
        with (self.out / "results.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        print(json.dumps(row), flush=True)


def footage(folder: Path) -> np.ndarray:
    files = sorted(p for p in folder.iterdir() if p.suffix.lower() in (".jpg", ".png"))[:80]
    return np.stack([cv2.imread(str(p))[..., ::-1] for p in files])


def caption_masks(n: int, h: int, w: int):
    colour, alpha = synth.caption(h, w)
    painted = synth.brush_over(alpha)
    return colour, alpha, painted, np.repeat(painted[None], n, 0)


def quality(bench: Bench, folders: list[Path]) -> None:
    """Each engine on the same real footage, compared with the true picture inside the removed area."""
    for folder in folders:
        truth = footage(folder)
        n, h, w = truth.shape[:3]
        colour, alpha, painted, masks = caption_masks(n, h, w)
        source = synth.overlay(truth, colour, alpha)
        r = crop_rects(painted)[0]
        cut = (slice(None), slice(r.y, r.y + r.h), slice(r.x, r.x + r.w))
        results = {"true picture": truth, "with caption": source}
        for name in ENGINES:
            bench.step(f"Quality of {name} on {folder.name}")
            engine = create(name)
            device = "cuda" if "cuda" in engine.devices else "cpu"
            engine.load(device)
            engine.sizing(r.h, r.w, memory_budget(device))
            engine.inpaint(source[cut].copy(), masks[cut], quiet)  # The first run includes one-time GPU tuning.
            with Peak() as p:
                filled = engine.inpaint(source[cut].copy(), masks[cut], quiet)
            engine.unload()
            whole = source.copy()
            whole[cut] = filled
            results[name] = whole
            bench.record(kind="quality", clip=folder.name, engine=name, frames=n, crop=[r.w, r.h],
                         fps=round(n / p.seconds, 1), **metrics.summary(whole[cut], truth[cut], masks[cut]),
                         outside=metrics.outside_change(whole, source, masks), **p.numbers())
        side_by_side(bench.out / f"compare_{folder.name}.mp4", results)


def side_by_side(path: Path, results: dict[str, np.ndarray]) -> None:
    tiles = []
    for name, frames in results.items():
        big = np.stack([cv2.resize(f, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC) for f in frames])
        for f in big:
            cv2.rectangle(f, (0, 0), (12 + 13 * len(name), 34), (0, 0, 0), -1)
            cv2.putText(f, name, (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 1, cv2.LINE_AA)
        tiles.append(big)
    rows = [np.concatenate(tiles[i : i + 2], axis=2) for i in range(0, len(tiles), 2)]
    synth.write_video(path, np.concatenate(rows, axis=1), fps=24, audio=False, options={"crf": "16"})


def make_clip(folder: Path, name: str, n: int) -> Path:
    path = folder / f"{name}_{n}.mp4"
    if not path.exists():
        h, w = SIZES[name]
        colour, alpha = synth.caption(h, w)
        synth.write_video(path, synth.overlay(synth.moving_camera(n, h, w), colour, alpha), options={"crf": "14"})
    return path


def project_for(path: Path, engine: str, device: str = "auto"):
    info, index = probe(path)
    doc = MaskDocument(info.width, info.height, len(index))
    ys, xs = np.nonzero(synth.brush_over(synth.caption(info.height, info.width)[1]))
    doc.rectangle(int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
    return Project(info.identity(), (info.width, info.height), doc, RefineSettings.for_height(info.height),
                   ProcessSettings(backend=engine, device=device), ExportSettings()), info, index


def resolution(bench: Bench, sizes: list[str], frames: int, engines: list[str]) -> None:
    """The whole pipeline on a caption one line high, as the app runs it."""
    for size in sizes:
        bench.step(f"Making the {size} test clip")
        path = make_clip(bench.out, size, frames)
        for name in engines:
            project, info, index = project_for(path, name)
            engines_ = Engines()
            for run in ("first", "again"):
                bench.step(f"{name} at {size}, {run}")
                with Peak() as p:
                    job = Job(project, info, index, engines_, quiet)
                    job.run([(0, len(index))])
                piece = job.found.pieces[0]
                bench.record(kind="resolution", size=size, engine=name, run=run,
                             device=engines_.device(engines_.get(name)),
                             frames=len(index), crop=[piece.region.rect.w, piece.region.rect.h],
                             window=piece.sizing["window"], scale=piece.sizing["scale"],
                             stages={k: round(v, 2) for k, v in job.summary.seconds.items()},
                             fps=round(len(index) / p.seconds, 2), **p.numbers())
                if run == "first":
                    shutil.rmtree(piece.store.folder)
            engines_.unload()
        compositor = Compositor(job.found.pieces, strict=True)
        for encoder in ("libx264", "h264_amf"):
            bench.step(f"Export at {size} with {encoder}")
            target = bench.out / f"export_{size}_{encoder}.mp4"
            with Peak() as p:
                export(info, index, compositor, target, ExportSettings(encoder, "high"), quiet, replace=True)
            bench.record(kind="export", size=size, encoder=encoder, fps=round(len(index) / p.seconds, 1),
                         size_mb=round(target.stat().st_size / 1e6, 1), **p.numbers())


def encoders(bench: Bench) -> None:
    """Encoding speed alone, for 8-bit and 10-bit 1080p."""
    frames = synth.moving_camera(60, 1080, 1920)
    for pix_fmt in ("yuv420p", "yuv420p10le"):
        for e in ENCODERS:
            if not supports(e.id, pix_fmt):
                bench.record(kind="encoder", encoder=e.id, pix_fmt=pix_fmt, supported=False)
                continue
            bench.step(f"Encoder {e.id}, {pix_fmt}")
            level = "high" if "high" in e.quality else "lossless"
            target = bench.out / f"enc_{e.id}_{pix_fmt}{e.containers[0]}"
            plain = bench.out / f"plain_{pix_fmt}.mkv"
            if not plain.exists():
                synth.write_video(plain, frames, codec="ffv1", pix_fmt=pix_fmt, audio=False)
            info, index = probe(plain)
            with Peak() as p:
                export(info, index, None, target, ExportSettings(e.id, level), quiet, replace=True)
            a, b = synth.read_rgb(plain)[::10].astype(np.float32), synth.read_rgb(target)[::10].astype(np.float32)
            bench.record(kind="encoder", encoder=e.id, pix_fmt=pix_fmt, supported=True, level=level,
                         fps=round(len(index) / p.seconds, 1), size_mb=round(target.stat().st_size / 1e6, 1),
                         psnr=round(float(10 * np.log10(255**2 / max(((a - b) ** 2).mean(), 1e-9))), 2))


def cpu(bench: Bench) -> None:
    """How slow the processor is when there is no usable GPU."""
    truth = synth.moving_camera(24, 480, 854)
    colour, alpha, painted, masks = caption_masks(24, 480, 854)
    r = crop_rects(painted)[0]
    cut = (slice(None), slice(r.y, r.y + r.h), slice(r.x, r.x + r.w))
    source = synth.overlay(truth, colour, alpha)[cut]
    for name in ENGINES[1:]:
        bench.step(f"{name} on the processor")
        engine = create(name)
        engine.load("cpu")
        engine.sizing(r.h, r.w, memory_budget("cpu"))
        with Peak() as p:
            filled = engine.inpaint(source.copy(), masks[cut], quiet)
        bench.record(kind="cpu", engine=name, crop=[r.w, r.h], fps=round(24 / p.seconds, 2),
                     **metrics.summary(filled, truth[cut], masks[cut]), seconds=p.seconds,
                     ram_gb=round(p.ram / GB, 2))
        engine.unload()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--footage", type=Path, nargs="*", default=[])
    parser.add_argument("--only", default="quality,resolution,encoders,cpu")
    parser.add_argument("--sizes", default=",".join(SIZES))
    parser.add_argument("--engines", default=",".join(ENGINES))
    parser.add_argument("--frames", type=int, default=90)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    os.environ["CLEANFRAME_RESULTS"] = str(args.out / "results")  # Never the user's own results.
    os.environ["CLEANFRAME_TEMP"] = str(args.out / "temp")
    shutil.rmtree(args.out / "results", ignore_errors=True)  # Start clean.
    parts, sizes, engines = args.only.split(","), args.sizes.split(","), args.engines.split(",")
    steps = (len(args.footage) * 4 * ("quality" in parts)
             + len(sizes) * (3 + 2 * len(engines)) * ("resolution" in parts)
             + 12 * ("encoders" in parts) + 3 * ("cpu" in parts))
    bench = Bench(args.out, steps)
    if "quality" in parts:
        quality(bench, args.footage)
    if "resolution" in parts:
        resolution(bench, sizes, args.frames, engines)
    if "encoders" in parts:
        encoders(bench)
    if "cpu" in parts:
        cpu(bench)
    print(f"FINISHED {bench.done} steps", flush=True)


if __name__ == "__main__":
    main()
