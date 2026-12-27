"""Is what is seen after a cut a leak from the shot before, or the engine's own doing?

    python tools/cut_control.py [--engine propainter] [--size 2160p] [--frames 24] [--scene hard_cut]

Reconstructs a scene with one cut, then its second shot alone, as a video in which the first shot does not exist. If
the error of every frame is the same both times, nothing of the first shot can have entered. Ends with 1 if they differ.
"""

from __future__ import annotations

import argparse
import dataclasses
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import isolated  # noqa: E402

isolated.enter(models=True)

from cleanframe.evaluation import regression as R  # noqa: E402
from cleanframe.evaluation.scenarios import SCENARIOS  # noqa: E402
from cleanframe.pipeline import store  # noqa: E402
from cleanframe.pipeline.reconstruct import Engines  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--engine", default="propainter", choices=R.ENGINES)
    p.add_argument("--size", default="2160p", choices=list(R.SIZES))
    p.add_argument("--frames", type=int, default=24)
    p.add_argument("--scene", default="hard_cut")
    a = p.parse_args()
    h, w = R.SIZES[a.size]
    whole = SCENARIOS[a.scene](a.frames, h, w)
    if len(whole.cuts) != 1:
        print(f"{a.scene} has {len(whole.cuts)} cuts; this needs exactly one")
        return 2
    cut = whole.cuts[0]
    alone = dataclasses.replace(whole, truth=whole.truth[cut:], source=whole.source[cut:], cuts=[], layers=[
        dataclasses.replace(x, start=max(x.start - cut, 0), stop=x.stop - cut) for x in whole.layers])
    engines, found = Engines(), {}
    try:
        for name, scenario in (("with the shot before", whole), ("second shot alone", alone)):
            with tempfile.TemporaryDirectory(prefix="cleanframe-cut-", ignore_cleanup_errors=True) as folder:
                before = set(Path(store.Library().root).rglob("*.run"))
                numbers, _ = R.run_case(scenario, a.engine, Path(folder), engines=engines)
                runs = sorted((e.window.start, e.window.stop) for e in map(store.named, set(Path(
                    store.Library().root).rglob("*.run")) - before))
            found[name] = numbers["error_by_frame"][cut if scenario is whole else 0:]
            print(f"{name}: runs of frames {runs}, working size {round(numbers['scale'] * 100)} %, "
                  f"cut leak {numbers.get('cut_leak_percent')}\n  error of each frame: {found[name]}", flush=True)
            if scenario is whole and any(lo < cut < hi for lo, hi in runs):
                print("A run of frames reaches across the cut.")
                return 1
    finally:
        engines.unload()
    same = found["with the shot before"] == found["second shot alone"]
    print("The same, frame for frame: nothing of the shot before is in it." if same else
          "DIFFERENT: the shot before changes what comes after the cut.")
    return 0 if same else 1


if __name__ == "__main__":
    raise SystemExit(main())
