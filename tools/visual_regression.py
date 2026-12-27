"""Reconstruct made-up videos whose true picture is known, and measure the result. See docs/VISUAL_REGRESSION.md.

    python tools/visual_regression.py OUT --suite routine
    python tools/visual_regression.py OUT --suite extended --repeat 2 --clips
    python tools/visual_regression.py OUT --suite routine --baseline tests/baselines/FILE.json
    python tools/visual_regression.py OUT --scenarios hard_cut,protected --engines sttn --sizes 720p --frames 40

OUT gets ``results.json``, ``results.md``, a picture per case in ``sheets`` and, with ``--clips``, moving comparisons.
Nothing is read from or written to a person's CleanFrame data: installed models are used for reading only.

Ends with 0 if every exact check held and nothing got worse than the baseline allows, 1 otherwise, 2 if something
that was asked for could not be run at all. Engines that are not installed are listed as not run, never as passed.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import isolated  # noqa: E402

OUT = next((Path(a) for a in sys.argv[1:] if not a.startswith("-")), None)
if OUT is None:
    raise SystemExit(__doc__)
isolated.enter(OUT / "home", models=True)
os.environ["CLEANFRAME_RESULTS"] = str(OUT / "work" / "results")  # Never a person's own results.
os.environ["CLEANFRAME_TEMP"] = str(OUT / "work" / "temp")

from cleanframe import __version__  # noqa: E402
from cleanframe.hardware import prepare_gpu_environment  # noqa: E402

prepare_gpu_environment()

from cleanframe.backends import create  # noqa: E402
from cleanframe.evaluation import regression as R  # noqa: E402
from cleanframe.evaluation.scenarios import SCENARIOS  # noqa: E402
from cleanframe.pipeline.reconstruct import Engines, model_identity  # noqa: E402

SHOWN = ("psnr", "ssim", "untouched_psnr", "error", "edge_error", "flicker", "warp_error", "cut_leak_percent",
         "outside_luma", "outside_colour", "protected_luma", "scale", "window", "frames_per_second", "vram_gb",
         "ram_gb")


def usable(engine: str) -> str:
    """Empty if the engine can run here, otherwise why not."""
    try:
        made = create(engine)
        made.load("cuda" if "cuda" in made.devices else "cpu")
        made.unload()
        return ""
    except Exception as exc:  # noqa: BLE001 - whatever stops it is the answer.
        return f"{type(exc).__name__}: {exc}".splitlines()[0][:200]


def plan(args) -> list[tuple[str, int, str, str]]:
    """Cases as (size, frames, scenario, engine), engines together so that each is loaded once per size."""
    if args.scenarios or args.sizes or args.suite is None:
        parts = [(size, args.frames or R.ROUTINE_FRAMES, args.scenarios.split(",") if args.scenarios else None,
                  args.engines.split(",") if args.engines else R.ENGINES)
                 for size in (args.sizes or "270p").split(",")]
    else:
        parts = [(size, args.frames or frames, scenes, args.engines.split(",") if args.engines else engines)
                 for size, frames, scenes, engines in R.SUITES[args.suite]]
    return [(size, frames, scene, engine) for size, frames, scenes, engines in parts for engine in engines
            for scene in (scenes or SCENARIOS)]


def table(cases: list[dict]) -> str:
    lines = ["| case | " + " | ".join(SHOWN) + " |", "|---|" + "---:|" * len(SHOWN)]
    for c in sorted(cases, key=R.key):
        lines.append(f"| {R.key(c)} | " + " | ".join("–" if c.get(k) is None else str(c[k]) for k in SHOWN) + " |")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("out", type=Path)
    parser.add_argument("--suite", choices=sorted(R.SUITES))
    parser.add_argument("--scenarios", help="names from scenarios.py, with commas")
    parser.add_argument("--engines", help="of " + ",".join(R.ENGINES))
    parser.add_argument("--sizes", help="of " + ",".join(R.SIZES))
    parser.add_argument("--frames", type=int)
    parser.add_argument("--repeat", type=int, default=1, help="run each case this often, to see how much runs differ")
    parser.add_argument("--repeat-scenes", help="repeat only these scenes; the others run once")
    parser.add_argument("--resume", action="store_true", help="keep the cases already in OUT/results.json")
    parser.add_argument("--baseline", type=Path, help="an earlier results.json to compare with")
    parser.add_argument("--write-baseline", type=Path, help="save this run as a baseline, with what it allows")
    parser.add_argument("--clips", action="store_true", help="also save moving comparisons")
    parser.add_argument("--keep", action="store_true", help="keep the videos of every case")
    args = parser.parse_args()
    if args.suite is None and not (args.scenarios or args.sizes):
        args.suite = "routine"
    cases_planned = plan(args)
    unknown = sorted({s for _, _, s, _ in cases_planned} - set(SCENARIOS)) + \
        sorted({e for *_, e in cases_planned} - set(R.ENGINES)) + sorted({s for s, *_ in cases_planned} - set(R.SIZES))
    if unknown:
        raise SystemExit(f"Not known: {', '.join(unknown)}")
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    not_run = {e: why for e in sorted({e for *_, e in cases_planned}) if (why := usable(e))}
    for engine, why in not_run.items():
        print(f"NOT RUN {engine}: {why}", flush=True)
    todo = [c for c in cases_planned if c[3] not in not_run]
    earlier = R.load(args.baseline) if args.baseline else {}
    about_then = json.loads(args.baseline.read_text("utf-8"))["about"] if args.baseline and earlier else {}
    cases, broken, failed, worse, spreads, differ = [], [], [], [], {}, {}
    if args.resume:
        cases = list(R.load(out / "results.json").values())
        have = {R.key(c) for c in cases}
        todo = [c for c in todo if f"{c[2]}/{c[3]}/{R.SIZES[c[0]][0]}p" not in have]
        for c in cases:
            for m, v in c.get("repeat_spread", {}).items():
                spreads[m] = max(spreads.get(m, 0.0), v)
        print(f"{len(cases)} cases were already measured and are kept", flush=True)
    again = set(args.repeat_scenes.split(",")) if args.repeat_scenes else None
    engines, loaded = None, None
    began = time.perf_counter()
    for n, (size, frames, scene, engine) in enumerate(todo):
        if loaded != (size, engine):
            if engines:
                engines.unload()
            engines, loaded = Engines(), (size, engine)
        h, w = R.SIZES[size]
        name = f"{scene}-{engine}-{size}"
        print(f"STEP {n}/{len(todo)} {name}", flush=True)
        work = out / "work" / name
        try:
            scenario = SCENARIOS[scene](frames, h, w)
            runs = []
            for k in range(args.repeat if again is None or scene in again else 1):
                shutil.rmtree(out / "work" / "results", ignore_errors=True)  # Every run starts with nothing made.
                numbers, pictures = R.run_case(scenario, engine, work, engines=engines, keep_export=args.keep)
                runs.append((numbers, pictures["result"]))
                if k == 0:
                    first, shown = numbers, pictures
            if len(runs) > 1:
                spread = {m: round(max(x[m] for x, _ in runs) - min(x[m] for x, _ in runs), 4) for m in R.FLOOR
                          if all(x.get(m) is not None for x, _ in runs)}
                first["repeat_spread"] = spread
                first["repeat_largest_pixel_difference"] = int(max(
                    abs(a.astype("int16") - runs[0][1]).max() for _, a in runs[1:]))
                for m, v in spread.items():
                    spreads[m] = max(spreads.get(m, 0.0), v)
            first["model"] = model_identity(engine)
            cases.append(first)
            R.sheet(out / "sheets" / f"{name}.png", shown, R.frames_to_show(scenario),
                    f"{scenario.title} | {engine} on {first['device']} | {w}x{h} | PSNR {first['psnr']} dB, "
                    f"SSIM {first['ssim']} in the removed part (untouched: {first['untouched_psnr']} dB)")
            if args.clips:
                R.clip(out / "clips" / f"{name}.mp4", shown)
            for problem in R.invariants(first):
                failed.append(f"{name}: {problem}")
                print(f"EXACT CHECK FAILED {name}: {problem}", flush=True)
            if (then := earlier.get(R.key(first))) is not None:
                limits = {k: tuple(v) for k, v in about_then.get("allowed", R.allowed()).items()}
                found = R.compare(first, then, limits)
                same = then.get("device") == first["device"]
                for line in found:
                    if same:
                        worse.append(f"{name}: {line}")
                    else:
                        differ.setdefault(name, []).append(line)
                    print(f"{'WORSE' if same else 'DIFFERENT HARDWARE, NOT JUDGED'} {name}: {line}", flush=True)
            print(json.dumps({k: first.get(k) for k in ("psnr", "ssim", "error", "seconds", "device")}), flush=True)
            R.save(out / "results.json", cases, {"unfinished": True})  # So that a run that is cut short keeps them.
        except Exception:  # noqa: BLE001 - one case must not end the others; it is listed.
            broken.append(f"{name}: {traceback.format_exc().strip().splitlines()[-1][:300]}")
            print(f"COULD NOT RUN {name}\n  " + traceback.format_exc().replace("\n", "\n  "), flush=True)
        finally:
            if not args.keep:
                shutil.rmtree(work, ignore_errors=True)
    if engines:
        engines.unload()
    shutil.rmtree(out / "work" / "results", ignore_errors=True)
    about = {"cleanframe": __version__, "made": time.strftime("%Y-%m-%d %H:%M"), "suite": args.suite or "chosen",
             "platform": platform.platform(), "devices": sorted({c["device"] for c in cases}),
             "repeat": args.repeat, "largest_spread_between_runs": spreads, "allowed": R.allowed(spreads),
             "engines_not_run": not_run, "cases_that_could_not_run": broken,
             "minutes": round((time.perf_counter() - began) / 60, 1)}
    try:
        import torch
        about["pytorch"] = torch.__version__
        about["gpu"] = torch.cuda.get_device_name(0) if torch.cuda.is_available() else None
    except ImportError:
        about["pytorch"] = None
    R.save(out / "results.json", cases, about)
    if args.write_baseline:
        R.save(args.write_baseline, [{k: v for k, v in c.items() if k not in R.NOT_KEPT} for c in cases],
               {k: v for k, v in about.items() if k != "minutes"})
    compared = [c for c in cases if R.key(c) in earlier]
    lines = [f"# Visual regression, {about['suite']}, CleanFrame {__version__}", "",
             f"{about['made']}, {about['platform']}, GPU: {about.get('gpu')}, PyTorch {about.get('pytorch')}", "",
             f"- cases run: {len(cases)} of {len(cases_planned)} planned",
             f"- exact checks failed: {len(failed)}",
             f"- engines not run: {', '.join(f'{k} ({v})' for k, v in not_run.items()) or 'none'}",
             f"- cases that could not run: {len(broken)}",
             f"- compared with a baseline: {len(compared)}" + (f" ({args.baseline})" if args.baseline else
                                                                " (none was given)"),
             f"- worse than the baseline allows: {len(worse)}",
             f"- different from a baseline made on other hardware, not judged: {sum(map(len, differ.values()))}",
             f"- largest difference between repeated runs: {spreads or 'not measured (one run each)'}", ""]
    for title, items in (("Exact checks that failed", failed), ("Worse than the baseline", worse),
                         ("Could not run", broken)):
        if items:
            lines += [f"## {title}", "", *(f"- {x}" for x in items), ""]
    lines += ["## Numbers", "", table(cases), ""]
    (out / "results.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines[:13]), flush=True)
    print(f"FINISHED {len(cases)} cases in {about['minutes']} min: {out / 'results.md'}", flush=True)
    return 1 if failed or worse else 2 if broken or not_run else 0


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    sys.exit(code)
