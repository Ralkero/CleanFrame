"""The measurements as tables for docs/ui/FRONTEND_BENCHMARKS.md:  python bench_tables.py OUT"""

import json
import sys
from pathlib import Path

from bench import CLIPS, share

out = Path(sys.argv[1])
W = ("widgets", "rust", "quick", "new")
NAMES = {"1080p24": "1080p, 24 fps", "1080p60": "1080p, 60 fps", "1440p24": "1440p, 24 fps", "4k24": "4K, 24 fps", "4k60": "4K, 60 fps",
         "vfr1080": "1080p, uneven frame times", "long1080p24": "1080p, 6,190 frames", "1080p24-cleaned": "1080p, two finished areas", "4k24-cleaned": "4K, two finished areas"}
data = {(c, w): json.loads((out / f"{w}-{c}.json").read_text("utf-8")) for c in CLIPS for w in W}


def three(v, digits=0) -> str:
    v = [x for x in v or [] if x is not None]
    return f"{share(v, .5):.{digits}f} / {share(v, .95):.{digits}f} / {max(v):.{digits}f}" if v else "not possible"


def table(title: str, cell, clips=CLIPS) -> None:
    print(f"\n### {title}\n\n| Video | Classic | Rust | Quick prototype | **New** |\n|---|---|---|---|---|")
    for c in clips:
        print(f"| {NAMES[c]} | " + " | ".join(cell(data[c, w]) for w in W) + " |")


def play(r) -> str:
    m = r["play"]
    k = 1 if m["at"][0] < 0.02 else 0
    at, f = m["at"][k:], m["frames"][k:]
    gaps = [1000 * (b - a) for a, b in zip(at, at[1:])]
    skipped = sum(max(0, b - a - 1) for a, b in zip(f, f[1:]))
    return f"{(len(at) - 1) / (at[-1] - at[0]):.1f} fps, {skipped} skipped, {three(gaps, 1)}"


full = ("1080p24", "4k24", "long1080p24")
print("### Starting, median and worst of six starts\n\n| | Classic | Rust | Quick prototype | **New** |\n|---|---|---|---|---|")
starts = {w: [json.loads(f.read_text("utf-8")) for f in out.glob(f"start-{w}-1080p24-*.json")] for w in W}
for name, key in (("Window visible", "window"), ("First picture of a 1080p video", "picture")):
    print(f"| {name} | " + " | ".join(f"{share([r[key] for r in starts[w]], .5):.2f} s / {max(r[key] for r in starts[w]):.2f} s" for w in W) + " |")
jobs = {w: json.loads((out / f"job-{w}.json").read_text("utf-8"))["job"]["ms"] for w in W}
print("| Preview key to first finished picture | " + " | ".join(f"{share(jobs[w], .5):.0f} ms / {max(jobs[w]):.0f} ms" for w in W) + " |")
alone = json.loads((out / "job-alone.json").read_text("utf-8"))["job"]
print(f"\nThe AI engine alone needs {share(alone, .5):.0f} ms for the whole clip (worst {max(alone):.0f}).")
table("Playing for 5 seconds: frames per second, skipped frames, gap between frames in ms", play)
table("Jump to any frame, ms", lambda r: three(r["seek"]["ms"]))
table("Step to the next frame, ms", lambda r: three(r["step"]["ms"], 1))
table("Fast dragging over the whole video: frames drawn of 150 asked in 2.5 s", lambda r: str(min(150, r["scrub"]["drawn"])), full)
for name, title, digits in (("timeline zoom", "Zooming the timeline, ms", 1), ("timeline scroll", "Scrolling the timeline, ms", 1), ("zoom", "Zooming the picture, ms", 1),
                            ("brush", "A brush movement, ms", 1), ("expansion", "Changing the expansion until the mask is redrawn, ms", 0), ("resize", "Changing the window size, ms", 1)):
    table(title, lambda r: three(r[name]["ms"], digits), full)
table("All thumbnails in view, ms", lambda r: f"{r['thumbnails']['ms'][0]:.0f}" if r["thumbnails"]["ms"] else "not possible")
table("Memory in MB, doing nothing / playing", lambda r: f"{r['at idle']['memory_mb']} / {r['at play']['memory_mb']}")
table("Processor, playing (100 % is one of 32 threads)", lambda r: f"{r['at play']['cpu_percent']:.0f} %")
table("Processor, doing nothing", lambda r: f"{r['at idle']['cpu_percent']:.1f} %")
table("Graphics card, playing: memory and load", lambda r: f"{r['at play']['vram_mb']} MB, {r['at play']['gpu_percent']:.0f} %")
