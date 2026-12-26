"""How far apart sound and picture really are: in the real window, with this computer's sound output.

    python tools/hidden_desktop.py python tools/check_sync.py [--only NAMES] [--out FILE] [--clips FOLDER]

Generated films flash and beep at the same moments. A picture counts as handed over when Qt gives it to Windows, and
one refresh of the screen later as visible, a beep as heard when Windows' mixer sends it to the output
(``loopback.py``). Both use the same clock. Above zero, the sound is late. The beeps are short
beeps 40 dB below full volume, so that hardly anybody notices them, and are found among other sounds too.

What this leaves out: the time inside the screen, the sound hardware and a wireless connection. Only a camera with a
microphone could measure those.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]
import isolated  # noqa: E402

HOME = isolated.enter()
os.environ.pop("CLEANFRAME_SILENT")
from clips import BEEP, CLICK, TONE, beeps, film  # noqa: E402
from loopback import Loopback  # noqa: E402
from quick_driver import Driver  # noqa: E402

LEVEL = 0.025  # Of the volume setting squared, times 0.4 for the clicks themselves.
SECONDS = 6
TIMES = [round(0.4 + 0.45 * n, 2) for n in range(12)]
MANY = {"24": 24, "23.976": 24000 / 1001, "25": 25, "29.97": 30000 / 1001, "30": 30, "50": 50, "59.94": 60000 / 1001,
        "60": 60}


def make(folder: Path) -> dict[str, dict]:
    """Films by name, with how to play them."""
    from fractions import Fraction

    out = {}

    def add(name, fps=25, rate=48000, codec="aac", ext=".mp4", channels=2, how=None, seconds=SECONDS, times=None,
            track=None, frames=None, **more) -> None:
        path = folder / f"{name}{ext}"
        n = frames or round(seconds * fps)
        if not path.exists():
            usual = [dict(samples=beeps(TIMES, seconds, rate, channels), rate=rate, codec=codec)]
            film(path, fps=Fraction(fps).limit_denominator(1001), frames=n, flashes=TIMES, times=times,
                 tracks=track or usual, size=(320, 180), **more)
        out[name] = {"path": path, **(how or {})}

    for name, fps in MANY.items():
        add(f"{name} fps", fps)
    uneven, t = [], 0.0
    while t < SECONDS:
        uneven.append(t)
        t += (1 / 60, 1 / 24, 1 / 30, 1 / 10)[len(uneven) // 9 % 4]
    add("uneven frames", 30, times=uneven, frames=len(uneven))
    add("file starts at 3 s", 24, start=3.0)
    add("sound begins 1 s late", 24, track=[dict(samples=beeps([t - 1 for t in TIMES if t > 1], SECONDS - 1, 48000),
                                                 rate=48000, codec="aac", delay=1.0)])
    add("sound begins 0.3 s early", 25, start=0.3, track=[dict(samples=beeps([t + .3 for t in TIMES], SECONDS, 48000),
                                                              rate=48000, codec="aac", delay=-0.3)])
    add("44.1 kHz mono mp3", 25, 44100, "libmp3lame", ".mkv", 1)
    add("opus", 25, 48000, "libopus", ".mkv")
    add("5.1 ac3", 24, 48000, "ac3", ".mkv", 6)
    add("96 kHz flac", 30, 96000, "flac", ".mkv")
    add("pause and seek", 30, how={"act": "seek"})
    add("loop", 30, how={"loop": (36, 90)})  # 1.2 to 3 s: four beeps a round.
    for speed in (0.5, 0.75, 1.25, 1.5, 2.0):
        add(f"speed {speed}", 60, how={"speed": speed})
    return out


def play(d: Driver, ear: Loopback, about: dict) -> dict:
    s = d.s
    d.open(about["path"])
    s.prefs.set("loop", "off")
    speed, loop = about.get("speed", 1.0), about.get("loop")
    s.play.setSpeed(speed)
    if loop:
        s.loop = loop
        s.prefs.set("loop", "custom")
    index, seen = s.index, []
    # A beep may fall between two frames. By how much is known, and is not the player's fault.
    lit = {(k := min(range(len(index)), key=lambda k, t=t: abs(index.time(k) - t))): (t - index.time(k)) / speed
           for t in TIMES}

    def swapped() -> None:
        if s.shown is not None and (not seen or seen[-1][1] != s.shown.serial):
            seen.append((time.perf_counter(), s.shown.serial, s.shown.index))

    from PySide6.QtCore import Qt

    link = d.window.frameSwapped.connect(swapped, Qt.ConnectionType.DirectConnection)
    ear.blocks.clear()
    d.spin(0.2)
    seen.clear()
    s.hearing.box.apart.clear()
    skipped = s.player.skipped
    pressed = time.perf_counter()
    s.play.play(loop[0] if loop else 0)
    if about.get("act") == "seek":
        for wait, where in ((1.3, 10), (0.9, 100), (1.6, 45)):
            d.spin(wait)
            s.play.toggle()
            d.spin(0.15)
            s.play.seek(where)
            d.spin(0.1)
            s.play.toggle()
        d.spin(2.5)
    elif loop:
        d.spin(6)
    else:
        d.until(lambda: not s.play.playing, SECONDS / speed + 5, "the end")
        d.spin(0.3)
    s.play.halt()
    d.spin(0.25)
    d.window.frameSwapped.disconnect(link)
    heard = [t for t in ear.beeps(TONE, BEEP, LEVEL * CLICK * 0.08) if t > pressed]
    screen = s.player.screen  # Handed over now, visible with the next refresh.
    flashes = [t + screen + lit[i] for t, _, i in seen if i in lit and t > pressed]
    pairs = [float(min(heard, key=lambda h, f=f: abs(h - f)) - f) * 1000 for f in flashes] if heard else []
    pairs = [p for p in pairs if abs(p) < 200]
    size = [abs(p) for p in pairs]
    first = seen[0][0] - pressed if seen else 0
    return {"flashes": len(flashes), "beeps": len(heard), "matched": len(pairs),
            "median_ms": round(statistics.median(pairs), 1) if pairs else None,
            "p95_ms": round(sorted(size)[max(0, int(len(size) * 0.95) - 1)], 1) if size else None,
            "worst_ms": round(max(size), 1) if size else None, "frame_ms": round(1000 / s.info.frame_rate, 1),
            "restarts": s.hearing.box.restarts, "skipped": s.player.skipped - skipped,
            "first_picture_ms": round(first * 1000), "state": s.hearing.box.state,
            "lag_ms": round(s.player.lag * 1000, 1), "spread": [round(p, 1) for p in pairs][:16]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", nargs="*", default=[])
    parser.add_argument("--out", type=Path)
    parser.add_argument("--clips", type=Path, default=ROOT / "build" / "sync-beeps")
    a = parser.parse_args()
    a.clips.mkdir(parents=True, exist_ok=True)
    films, results = make(a.clips), {}
    d = Driver((1100, 700), ai=False)
    d.s.prefs.set("volume", LEVEL**0.5)
    try:
        with Loopback() as ear:
            d.spin(0.4)
            for name, about in films.items():
                if not a.only or any(o in name for o in a.only):
                    results[name] = r = play(d, ear, about)
                    print(f"{name:26}", {k: v for k, v in r.items() if k != "spread"}, r["spread"], flush=True)
    finally:
        d.close()
    if a.out:
        a.out.write_text(json.dumps(results, indent=1), "utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
