"""Measures today's window and both prototypes with the same videos, jumps, strokes and window sizes.

    python tools/hidden_desktop.py <python> experiments/frontend/tools/bench.py OUT [--only rust,quick,widgets]
        [--clips 1080p24,...] [--starts 5]
    python experiments/frontend/tools/bench.py --table OUT      prints what was measured

One program at a time, on a desktop that nobody sees. Memory, CPU and graphics card are read from outside the programs,
in the same way for all. Finished results for the "cleaned" videos are made once, with the Fast method.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import sys
import threading
import time
from pathlib import Path

import psutil

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import isolated  # noqa: E402

BUILD = ROOT / "build" / "p14"
STORE = BUILD / "bench"
CLIPS = {"1080p24": 480, "1080p60": 0, "1440p24": 0, "4k24": 0, "4k60": 0, "vfr1080": 0, "long1080p24": 0,
         "1080p24-cleaned": 0, "4k24-cleaned": 0}



def environment(out: Path) -> dict:
    env = {**os.environ, **isolated.variables(ROOT / "local" / "home")}
    env.update(CLEANFRAME_RESULTS=str(STORE / "results"),
               CLEANFRAME_TEMP=str(out / "temp"), CLEANFRAME_CACHE=str(out / "none"), PYTHONUTF8="1")
    for key in ("CLEANFRAME_RESULTS", "CLEANFRAME_TEMP"):
        Path(env[key]).mkdir(parents=True, exist_ok=True)
    env["PATH"] = str(BUILD / "ffmpeg" / "bin") + os.pathsep + env["PATH"]
    return env


def prepare(clip: str, env: dict) -> Path:
    """A project of which every frame is finished, made by the real worker."""
    from cleanframe.masks import MaskDocument, RefineSettings
    from cleanframe.media import probe
    from cleanframe.project import ProcessSettings, Project

    path = STORE / f"{clip}-cleaned.cleanframe"
    if path.exists():
        return path
    info, index = probe(BUILD / "media" / f"{clip}.mp4")
    k = info.height / 1080
    doc = MaskDocument(info.width, info.height, len(index))
    doc.rectangle(470 * k, 870 * k, 1450 * k, 950 * k)
    doc.add_layer()
    doc.rectangle(1510 * k, 40 * k, 1790 * k, 90 * k)
    r, p = RefineSettings(1, 1), ProcessSettings(backend="opencv")
    from dataclasses import replace
    doc.defaults = replace(doc.defaults, backend="opencv", expand=1, feather=1)
    project = Project(info.identity(), (info.width, info.height), doc, refine=r, process=p)
    new = path.with_suffix(".new")
    project.save(new)
    worker = subprocess.Popen([sys.executable, "-m", "cleanframe.worker"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              env=env, text=True, encoding="utf-8")
    worker.stdin.write(json.dumps({"id": 1, "op": "reconstruct", "project": str(new), "ranges": [[0, len(index)]],
                                   "areas": None, "force": False, "quick": False}) + "\n")
    worker.stdin.flush()
    for line in worker.stdout:
        m = json.loads(line)
        if m.get("event") in ("done", "failed"):
            print(clip, m["event"], m.get("seconds"), m.get("message", ""), flush=True)
            break
    worker.stdin.write(json.dumps({"op": "shutdown"}) + "\n")
    worker.stdin.close()
    worker.wait(30)
    if m["event"] == "done":
        new.replace(path)
    return path


def plan(frames: int, height: int, full: bool, start_only: bool) -> list[dict]:
    if start_only:
        return [{"wait": "shown"}, {"wait": "300"}]
    rnd = random.Random(14)
    middle = frames // 3
    seconds = min(5.0, frames / 60)
    steps = [{"wait": "shown"}, {"measure": "thumbnails"}, {"measure": "idle", "seconds": 5},
             {"measure": "seek", "frames": [rnd.randrange(frames) for _ in range(30)]},
             {"measure": "step", "frames": [middle + i for i in range(30)]},
             {"measure": "seek", "frames": [0]}, {"wait": "300"}, {"measure": "play", "seconds": seconds}, {"wait": "500"}]
    if full:
        steps += [{"measure": "scrub", "frames": [round(i * (frames - 1) / 149) for i in range(150)]},
                  {"measure": "timeline zoom", "count": 60}, {"measure": "timeline scroll", "count": 60},
                  {"measure": "zoom", "count": 40}, {"measure": "brush", "count": 100}, {"measure": "expansion", "count": 20},
                  {"measure": "resize", "count": 15}]
    return steps


JOBS = [60, 110, 160, 210, 260, 310, 360, 410]


def job_project(path: Path, shift: int) -> Path:
    """One painted area at a place of its own, so that no program finds the results of another."""
    from dataclasses import replace

    from cleanframe.masks import MaskDocument, RefineSettings
    from cleanframe.media import probe
    from cleanframe.project import ProcessSettings, Project

    info, index = probe(BUILD / "media" / "1080p24.mp4")
    doc = MaskDocument(info.width, info.height, len(index))
    doc.rectangle(470, 860 + shift, 1450, 940 + shift)
    doc.defaults = replace(doc.defaults, backend="opencv", expand=1, feather=1)
    Project(info.identity(), (info.width, info.height), doc, refine=RefineSettings(1, 1),
            process=ProcessSettings(backend="opencv")).save(path)
    return path


def jobs(out: Path, env: dict) -> int:
    """How long a preview of one second takes: the AI engine alone, and from the key until the picture in each window."""
    stamp = int(time.time())

    def fresh(who: str) -> dict:
        """Results of an area count for it wherever it is moved to, so every program needs an empty folder."""
        store = out / "job-results" / f"{stamp}-{who}"
        store.mkdir(parents=True)
        return {**env, "CLEANFRAME_RESULTS": str(store)}

    shift = random.randrange(8) * 4
    project = job_project(out / "job-alone.cleanframe", shift)
    worker = subprocess.Popen([sys.executable, "-m", "cleanframe.worker"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              env=fresh("alone"), text=True, encoding="utf-8")
    ms = []
    for n, i in enumerate([None, *JOBS]):
        begun = time.perf_counter()
        ask = {"id": n, "op": "hello"} if i is None else {
            "id": n, "op": "reconstruct", "project": str(project), "ranges": [[i - 12, i + 13]], "areas": None, "force": False, "quick": False}
        worker.stdin.write(json.dumps(ask) + "\n")
        worker.stdin.flush()
        while (m := json.loads(worker.stdout.readline())).get("event") not in ("done", "failed") or m.get("id") != n:
            pass
        if i is not None:
            ms.append(1000 * (time.perf_counter() - begun))
            assert m["event"] == "done", m
    worker.stdin.write(json.dumps({"op": "shutdown"}) + "\n")
    worker.stdin.close()
    worker.wait(30)
    (out / "job-alone.json").write_text(json.dumps({"job": ms}), "utf-8")
    print(f"engine alone: median {share(ms, .5):.0f}  worst {max(ms):.0f} ms", flush=True)
    for k, which in enumerate(("widgets", "rust", "quick", "new"), 1):
        r = run(which, job_project(out / f"job-{which}.cleanframe", shift + k), [{"wait": "shown"}, {"wait": "engine"}, {"measure": "job", "frames": JOBS}],
                out / "job", fresh(which), True)
        (out / f"job-{which}.json").write_text(json.dumps(r), "utf-8")
        ms = [x for x in r.get("job", {}).get("ms", []) if x]
        print(f"{which}: " + (f"median {share(ms, .5):.0f}  worst {max(ms):.0f} ms  n={len(ms)}" if ms else "nothing measured"), "exit", r["exit"], r.get("trouble", ""), flush=True)
    return 0


def tree(pid: int) -> list:
    try:
        me = psutil.Process(pid)
        return [me, *me.children(recursive=True)]
    except psutil.NoSuchProcess:
        return []


def graphics(pids: set, into: dict) -> None:
    """Memory and load of the graphics card for these programs, from Windows' own counters."""
    script = ("(Get-Counter '\\GPU Process Memory(*)\\Dedicated Usage','\\GPU Engine(*)\\Utilization Percentage' -SampleInterval 2 "
              "-MaxSamples 1).CounterSamples | Where-Object CookedValue -gt 0 | ForEach-Object { \"$($_.Path)|$($_.CookedValue)\" }")
    text = subprocess.run(["pwsh", "-NoProfile", "-Command", script], capture_output=True, text=True).stdout
    memory = load = 0.0
    for line in text.splitlines():
        path, _, value = line.rpartition("|")
        if any(f"pid_{p}_" in path for p in pids):
            if "dedicated usage" in path:
                memory += float(value)
            elif "engtype_3d" in path or "engtype_copy" in path:
                load += float(value)
    into.update(vram_mb=round(memory / 2**20), gpu_percent=round(load, 1))


def run(which: str, video: Path, steps: list, out: Path, env: dict, ai: bool = False) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    script = out / f"steps-{which}.json"
    text = [{**s, "measure": "seek"} if s.get("measure") == "step" else s for s in steps]
    script.write_text(json.dumps(text), "utf-8")
    names = [s["measure"] for s in steps if "measure" in s]
    if which == "rust":
        command = [str(BUILD / "target" / "release" / "cleanframe-studio.exe"), "--no-vsync", "--script", str(script),
                   "--out", str(out / "rust"), "--data", str(out / "rust-data"), *([] if ai else ["--no-ai"]), str(video)]
    else:
        command = [sys.executable, str(HERE / "bench_qt.py"), which, str(script), str(video), *(["--ai"] if ai else [])]
    begun = time.time()
    log = (out / f"{which}.log").open("w", encoding="utf-8")
    p = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=log, env=env, text=True, encoding="utf-8")
    result: dict = {"frontend": which, "clip": video.stem}
    phase, cpu, sampler, info = "", {}, None, {}
    guard = threading.Timer(150, p.kill)
    guard.start()

    def times() -> dict:
        got = {}
        for q in tree(p.pid):
            try:
                t = q.cpu_times()
                got[q.pid] = t.user + t.system
            except psutil.Error:
                pass
        return got

    for line in p.stdout:
        line = line.strip()
        if line.startswith("WINDOW"):
            result["window"] = float(line.split()[1]) - begun
        elif line.startswith("PICTURE"):
            result["picture"] = float(line.split()[1]) - begun
        elif line == "PHASE end":
            took, now = time.perf_counter() - since, times()
            info["cpu_percent"] = round(100 * sum(v - cpu.get(k, 0) for k, v in now.items()) / took, 1)
            memory = 0
            for q in tree(p.pid):
                try:
                    memory += q.memory_full_info().uss
                except psutil.Error:
                    pass
            info["memory_mb"] = round(memory / 2**20)
            sampler.join()
            result[phase] = info
        elif line.startswith("PHASE"):
            phase, info, cpu, since = "at " + line.split()[1], {}, times(), time.perf_counter()
            sampler = threading.Thread(target=graphics, args=({q.pid for q in tree(p.pid)}, info))
            sampler.start()
        elif line.startswith("{"):
            m = json.loads(line)
            name = names.pop(0)
            m.pop("measure")
            result[name if name not in result else f"{name} again"] = m
        elif "WRONG" in line or "GAVE UP" in line:
            result.setdefault("trouble", []).append(line)
    p.wait()
    guard.cancel()
    result["exit"], result["missing"] = p.returncode, names
    return result


def share(v: list, p: float) -> float:
    v = sorted(v)
    return v[min(len(v) - 1, int(len(v) * p))]


def main() -> int:
    a = argparse.ArgumentParser()
    a.add_argument("out", type=Path)
    a.add_argument("--only", default="widgets,rust,quick")
    a.add_argument("--clips", default=",".join(CLIPS))
    a.add_argument("--full", default="1080p24,4k24,long1080p24")
    a.add_argument("--starts", type=int, default=0)
    a.add_argument("--jobs", action="store_true")
    a.add_argument("--table", action="store_true")
    a = a.parse_args()
    out = a.out.resolve()
    if a.table:
        return table(out)
    from cleanframe.media import probe

    env = environment(out)
    if a.jobs:
        return jobs(out, env)
    done = 0
    clips = a.clips.split(",")
    everything = [(c, w) for c in clips for w in a.only.split(",")]
    for clip, which in everything:
        print(f"STEP {done}/{len(everything)} {which} {clip}", flush=True)
        video = prepare(clip.removesuffix("-cleaned"), env) if clip.endswith("-cleaned") else BUILD / "media" / f"{clip}.mp4"
        info, index = probe(BUILD / "media" / f"{clip.removesuffix('-cleaned')}.mp4")
        for n in range(max(1, a.starts)):
            r = run(which, video, plan(len(index), info.height, clip in a.full.split(","), bool(a.starts)), out / clip, env)
            r.update(clip=clip, fps=info.frame_rate, frames=len(index), run=n)
            name = f"start-{which}-{clip}-{n}" if a.starts else f"{which}-{clip}"
            (out / f"{name}.json").write_text(json.dumps(r), "utf-8")
        done += 1
        print(f"[{done}/{len(everything)}] {which} {clip}: window {r.get('window', 0):.2f} s, picture {r.get('picture', 0):.2f} s",
              "exit", r["exit"], "missing", r["missing"], r.get("trouble", ""), flush=True)
    print("FINISHED", flush=True)
    return 0


def table(out: Path) -> int:
    rows = [json.loads(f.read_text("utf-8")) for f in sorted(out.glob("*.json")) if not f.name.startswith("job-")]
    order = {"widgets": 0, "rust": 1, "quick": 2, "new": 3}
    rows.sort(key=lambda r: (list(CLIPS).index(r["clip"]), order[r["frontend"]]))
    starts: dict = {}
    for r in rows:
        if "idle" not in r and "picture" in r:
            starts.setdefault((r["clip"], r["frontend"]), []).append((r["window"], r["picture"]))
    for (clip, which), v in starts.items():
        print(f"start {clip:16} {which:8} window {share([x[0] for x in v], .5):.2f} (worst {max(x[0] for x in v):.2f})  "
              f"picture {share([x[1] for x in v], .5):.2f} (worst {max(x[1] for x in v):.2f})  n={len(v)}")
    for r in (r for r in rows if "idle" in r):
        print(f"\n== {r['clip']}  {r['frontend']}   window {r['window']:.2f} s  picture {r['picture']:.2f} s")
        for k in ("at idle", "at play"):
            print("  ", k, r.get(k))
        for k, m in r.items():
            if not isinstance(m, dict) or k.startswith("at "):
                continue
            if "at" in m:
                # The picture that was there before does not count, only what playing brings.
                begin = 1 if len(m["frames"]) > 1 and m["at"][0] < 0.02 else 0
                m = {**m, "at": m["at"][begin:], "frames": m["frames"][begin:]}
                gaps = [1000 * (b - a) for a, b in zip(m["at"], m["at"][1:])]
                if gaps:
                    skipped = sum(max(0, b - a - 1) for a, b in zip(m["frames"], m["frames"][1:]))
                    fps = (len(m["at"]) - 1) / (m["at"][-1] - m["at"][0])
                    print(f"   play: first after {1000 * m['at'][0]:.0f} ms, {fps:.1f} of {r['fps']:.1f} frames/s, skipped {skipped} of {m['frames'][-1] - m['frames'][0]}, "
                          f"gap median {share(gaps, .5):.1f} p95 {share(gaps, .95):.1f} worst {max(gaps):.1f}  cleaned {m.get('cleaned')}")
            elif "asked" in m:
                print(f"   {k}: {m['drawn']} of {m['asked']} drawn in {m['seconds']:.1f} s")
            elif m.get("ms"):
                v = [x for x in m["ms"] if x is not None]
                print(f"   {k}: median {share(v, .5):.1f}  p95 {share(v, .95):.1f}  worst {max(v):.1f} ms  n={len(v)}" + (f"  lost {len(m['ms']) - len(v)}" if len(v) < len(m['ms']) else "") + (f"  made {m['count']}" if "count" in m else ""))
            elif "ms" in m:
                print(f"   {k}: not possible")
    return 0


if __name__ == "__main__":
    sys.exit(main())
