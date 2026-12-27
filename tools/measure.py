"""Measures what the frame-by-frame benchmark leaves out: sound, waveform, exports, the queue, closing, the AI's speed.

    python tools/hidden_desktop.py python tools/measure.py OUT.json [--only play,wave,...] [--src FOLDER]

``--src`` measures the source code of another version with the same clips and the same steps; what it does not have is
left out. Each part runs in a program and in folders of its own, so nothing is warm from the one before. Sound is played
through the real output, at a hundredth of the volume. The films come from ``tools/acceptance_films.py``.

    play     playing films with sound, muted and without a sound track: processor, memory, frames
    decode   processor time for decoding sound alone
    wave     making, reading and holding a waveform
    export   a finished film: all of it, a part of it, and a part of which nothing is finished
    queue    opening the window with 0, 20 and 60 waiting jobs
    close    from asking the window to close until the program has ended
    ai       the engines on the graphics card
"""

from __future__ import annotations

import json
import os
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
MEDIA = ROOT / "build" / "p14" / "media"
PARTS = ("play", "decode", "wave", "export", "queue", "close", "ai")


def tell(**what) -> None:
    print("RESULT " + json.dumps(what), flush=True)


def memory() -> float:
    import psutil

    me = psutil.Process()
    return sum(p.memory_full_info().uss for p in [me, *me.children(recursive=True)]) / 2**20


# -- each of these runs in a program of its own
def play(film: str, how: str, seconds: str) -> None:
    import psutil
    from quick_driver import Driver

    d = Driver((1920, 1080), ai=False)
    s = d.s
    d.open(film)
    if hasattr(s, "hearing"):
        s.prefs.set("volume", 0.01)
        s.prefs.set("muted", how == "muted")
        if hasattr(s, "waves"):
            d.until(lambda: s.waves.idle, 60, "the waveform")
    d.spin(1.5)
    still, seen = memory(), []
    from PySide6.QtCore import Qt

    d.window.frameSwapped.connect(lambda: seen.append((time.perf_counter(), s.shown.index if s.shown else -1)),
                                  Qt.ConnectionType.DirectConnection)
    me, skipped = psutil.Process(), s.player.skipped if hasattr(s.player, "skipped") else 0
    s.play.play(0)
    d.spin(1.0)
    used, began, seen[:] = me.cpu_times(), time.perf_counter(), []
    d.spin(float(seconds))
    after, took = me.cpu_times(), time.perf_counter() - began
    frames = [seen[0]] if seen else []
    for t, i in seen:
        if i != frames[-1][1]:
            frames.append((t, i))
    playing = memory()
    s.play.halt()
    gaps = np.diff([t for t, _ in frames]) * 1000
    asked = 1000 / s.info.frame_rate
    box = getattr(getattr(s, "hearing", None), "box", None)
    tell(cpu=round(100 * (after.user + after.system - used.user - used.system) / took, 1), idle_mb=round(still),
         playing_mb=round(playing), frames=len(frames), missing=frames[-1][1] - frames[0][1] + 1 - len(frames),
         skipped=(s.player.skipped - skipped) if hasattr(s.player, "skipped") else None,
         gap_median=round(float(np.median(gaps)), 2), gap_p95=round(float(np.percentile(gaps, 95)), 2),
         gap_worst=round(float(gaps.max()), 2), gap_wanted=round(asked, 2), sound=box.state if box else "not there",
         apart_ms=round(1000 * max(map(abs, box.apart)), 2) if box and box.apart else None)
    d.close()


def decode(film: str) -> None:
    from cleanframe.media import probe
    from cleanframe.media.sound import SPEEDS, SoundReader, programme

    info, index = probe(film)
    out = {}
    for track in info.audio:
        for speed in (1.0, SPEEDS[1]):
            reader = SoundReader(info, index, track.index, 48000)
            length = index.time(len(index) - 1)
            began = time.process_time()
            n = sum(len(b) for b in programme(reader, (0.0, length), None, speed))
            out[f"{track.codec} ×{speed:g}"] = round(100 * (time.process_time() - began) / (n / 48000), 2)
            reader.close()
    tell(percent_of_a_thread=out)


def wave(film: str) -> None:
    from cleanframe.media import probe
    from cleanframe.media.waveform import Maker, Waveform, load, place, save

    info, index = probe(film)
    before = memory()
    length = index.time(len(index) - 1)
    w = Waveform(length)
    maker, began, first = Maker(info, index, info.audio[0].index, w), time.perf_counter(), 0.0
    for part in range(len(w.done)):
        maker.make(part)
        first = first or time.perf_counter() - began
    took = time.perf_counter() - began
    held = memory() - before
    path = place(info, info.audio[0].index)
    path.parent.mkdir(parents=True, exist_ok=True)
    save(path, w)
    maker.close()
    began = time.perf_counter()
    assert load(path, length) is not None
    tell(film_seconds=round(length), first_part_ms=round(1000 * first), all_ms=round(1000 * took),
         read_again_ms=round(1000 * (time.perf_counter() - began), 1),
         bins_mb=round(sum(x.nbytes for x in w.levels) / 2**20, 2), program_grew_mb=round(held, 1),
         file_kb=round(path.stat().st_size / 1024))


class Worker:
    def __init__(self) -> None:
        self.p = subprocess.Popen([sys.executable, "-m", "cleanframe.worker"], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
        self.n = 0
        self.ask(op="hello")

    def ask(self, **message) -> tuple[float, dict]:
        self.n += 1
        began = time.perf_counter()
        self.p.stdin.write(json.dumps({"id": self.n, **message}) + "\n")
        self.p.stdin.flush()
        for line in self.p.stdout:
            m = json.loads(line)
            if m.get("id") == self.n and m.get("event") in ("done", "failed"):
                if m["event"] == "failed":
                    raise SystemExit(f"The worker says: {m}")
                return time.perf_counter() - began, m
        raise SystemExit("The worker ended")

    def close(self) -> None:
        self.p.stdin.write(json.dumps({"op": "shutdown"}) + "\n")
        self.p.stdin.close()
        self.p.wait(60)


def project(film: str, engine: str, path: Path) -> tuple[Path, int]:
    from dataclasses import replace

    from cleanframe.masks import MaskDocument, RefineSettings
    from cleanframe.media import probe
    from cleanframe.project import ProcessSettings, Project

    info, index = probe(film)
    k = info.height / 1080
    doc = MaskDocument(info.width, info.height, len(index))
    doc.rectangle(470 * k, 870 * k, 1450 * k, 950 * k)
    doc.defaults = replace(doc.defaults, backend=engine, expand=1, feather=1)
    Project(info.identity(), (info.width, info.height), doc, refine=RefineSettings(1, 1),
            process=ProcessSettings(backend=engine)).save(path)
    return path, len(index)


def export(film: str) -> None:
    home = Path(os.environ["CLEANFRAME_HOME"])
    file, n = project(film, "opencv", home / "a.cleanframe")
    a, b = n // 4, n // 2
    w, out = Worker(), {}
    new = "range" in Path(sys.modules["cleanframe"].__file__).with_name("worker.py").read_text("utf-8").split(
        "def do_export")[1].split("def do_clear")[0]

    def write(name: str, **more) -> None:
        target = home / f"{name}.mp4"
        seconds, m = w.ask(op="export", project=str(file), target=str(target), **more)
        out[name] = {"seconds": round(seconds, 2), "mb": round(target.stat().st_size / 1e6, 1)}

    if new:
        write("a quarter, nothing finished", range=[a, b])
    out["cleaning the whole film"] = {"seconds": round(w.ask(op="reconstruct", project=str(file), ranges=[[0, n]],
                                                            areas=None, force=False, quick=False)[0], 2)}
    for turn in ("", ", again"):
        write("the whole film, finished" + turn)
        if new:
            write("a quarter, finished" + turn, range=[a, b])
    w.close()
    tell(frames=n, **out)


def ai(small: str, large: str, frames: str) -> None:
    out, w = {}, Worker()
    for film, engine in ((small, "propainter"), (small, "sttn"), (small, "lama"), (large, "propainter")):
        file, _ = project(film, engine, Path(os.environ["CLEANFRAME_HOME"]) / f"{engine}.cleanframe")
        done = [w.ask(op="reconstruct", project=str(file), ranges=[[0, int(frames)]], areas=None, force=True,
                      quick=False) for _ in range(3)]
        times, about = [t for t, _ in done], done[-1][1]["summary"]
        made = about["frames_rendered"]
        out[f"{engine} {Path(film).stem}"] = {
            "first_s": round(times[0], 1), "then_s": round(statistics.mean(times[1:]), 1), "frames": made,
            "fps": round(made / statistics.mean(times[1:]), 2), "scale": about["scale"],
            "failed_calls": [m["summary"]["failed_calls"] for _, m in done]}
    w.close()
    tell(**out)


def queue(film: str, count: str) -> None:
    """Fills the list like a window does, and ends. Then ``start`` opens one."""
    from cleanframe.desk.keep import Keep
    from cleanframe.desk.queue import Task, to_data
    from cleanframe.media import probe

    home = Path(os.environ["CLEANFRAME_HOME"])
    file, n = project(film, "opencv", home / "a.cleanframe")
    keep, tasks = Keep(home / "queue"), []
    for k in range(int(count)):
        t = Task("export", f"Export {k}", "p", film, source=probe(film)[0].identity(), ranges=[(0, n)],
                 target=str(home / f"{k}.mp4"))
        keep.folder.mkdir(parents=True, exist_ok=True)
        keep.snapshot(t.id).write_bytes(file.read_bytes())
        tasks.append(to_data(t))
    began = time.perf_counter()
    keep.save(tasks, closed=True)
    saved = time.perf_counter() - began
    if hasattr(keep, "release"):  # Since 1.4D a list belongs to the program that wrote it until that ends.
        keep.release()
    began = time.perf_counter()
    found, notes = Keep(home / "queue").load()
    assert len(found) == int(count) and not notes
    tell(write_ms=round(1000 * saved, 1), read_ms=round(1000 * (time.perf_counter() - began), 1))
    again = Keep(home / "queue")
    again.save(found, closed=True)


def start(count: str) -> None:
    began = float(os.environ["BEGAN"])
    from quick_driver import Driver

    d = Driver((1920, 1080), ai=False)
    drawn = []
    d.window.frameSwapped.connect(lambda: drawn.append(time.time()))
    d.until(lambda: len(d.s.work.queue.tasks) >= int(count), 30, "the queue")
    d.window.update()  # An idle window draws nothing by itself.
    d.until(lambda: drawn, 30, "a picture")
    tell(window_with_queue_s=round(time.time() - began, 2), jobs=len(d.s.work.queue.tasks))
    d.close()


def close(film: str, engine: str) -> None:
    from quick_driver import Driver

    d = Driver((1920, 1080), ai=engine == "ai")
    d.open(film)
    if engine == "ai":
        d.until(lambda: bool(d.s.engine.hardware), 90, "the engine")
    d.s.play.play(0)
    d.spin(1.5)
    tell(asked=time.time())
    d.close()
    tell(window_gone=time.time())


# -- the program that starts the others
def run(env: dict, *command, **more) -> dict:
    done = {}
    guard = None
    with tempfile.TemporaryFile("w+", encoding="utf-8") as err:
        p = subprocess.Popen([sys.executable, __file__, "--part", *map(str, command)], env={**env, **more}, text=True,
                             stdout=subprocess.PIPE, stderr=err, encoding="utf-8")
        guard = threading.Timer(900, p.kill)
        guard.start()
        for line in p.stdout:
            if line.startswith("RESULT "):
                done.update(json.loads(line[7:]))
        p.wait()
        guard.cancel()
        done["ended"] = time.time()
        if p.returncode:
            err.seek(0)
            raise SystemExit(f"{command} ended with {p.returncode}:\n{err.read()[-3000:]}")
    return done


def main() -> int:
    import argparse
    import shutil

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("out", type=Path)
    parser.add_argument("--only", default=",".join(PARTS))
    parser.add_argument("--src", type=Path, default=ROOT / "src")
    parser.add_argument("--films", type=Path, default=ROOT / "build" / "acc14c" / "films")
    a = parser.parse_args()
    sys.path.insert(0, str(ROOT / "tools"))
    import isolated

    old = not (a.src / "cleanframe" / "media" / "sound.py").exists()
    result: dict = {"src": str(a.src), "when": time.strftime("%Y-%m-%d %H:%M")}
    base = Path(tempfile.mkdtemp(prefix="cleanframe-measure-"))

    def fresh(name: str, models: bool = False) -> dict:
        home = base / name
        home.mkdir()
        env = {**os.environ, **isolated.variables(home), "QT_D3D_NO_VBLANK_THREAD": "1",
               "PYTHONPATH": os.pathsep.join((str(a.src.resolve()), str(ROOT / "tools"), str(ROOT / "tests")))}
        env.pop("CLEANFRAME_SILENT")
        if models:
            isolated.lend(home)
            env.update(isolated.kernels())
        return env

    films = {"1080p, 24 fps": MEDIA / "1080p24.mp4", "4K, 24 fps": MEDIA / "4k24.mp4",
             "4K, 60 fps": a.films / "film-4k60.mp4",
             "4K, 24 fps, two tracks": a.films / "film.mp4"}
    wanted = a.only.split(",")
    try:
        for n, part in enumerate(wanted):
            print(f"STEP {n + 1}/{len(wanted)} {part}", flush=True)
            got: dict = {}
            if part == "play":
                for name, film in films.items():
                    for how in ("as it is",) if old else ("sound", "muted"):
                        got[f"{name}, {how}"] = run(fresh(f"play{len(got)}"), "play", film, how, 7)
                got["4K, 60 fps, no sound track"] = run(fresh("play-none"), "play", MEDIA / "4k60.mp4", "as it is", 7)
            elif part in ("decode", "wave") and not old:
                chosen = {"two tracks": films["4K, 24 fps, two tracks"]} if part == "decode" else {
                    "4 minutes": MEDIA / "long1080p24.mp4", "2 hours": a.films / "two-hours.mp4"}
                got = {k: run(fresh(f"{part}-{k}"), part, f) for k, f in chosen.items()}
            elif part == "export":
                got = run(fresh("export"), "export", films["4K, 24 fps"])
            elif part == "queue" and not old:
                for count in (0, 20, 60):
                    env = fresh(f"queue-{count}")
                    if count:
                        got[f"{count} jobs on disk"] = run(env, "queue", films["1080p, 24 fps"], count)
                    got[f"{count} jobs"] = [run(env, "start", count, BEGAN=str(time.time()))["window_with_queue_s"]
                                            for _ in range(3)]
            elif part == "close":
                for engine in ("none", "ai"):
                    times = []
                    for k in range(3):
                        r = run(fresh(f"close-{engine}-{k}", engine == "ai"), "close", films["4K, 24 fps"], engine)
                        times.append([round(r["window_gone"] - r["asked"], 2), round(r["ended"] - r["asked"], 2)])
                    got[f"AI engine: {engine}"] = {"window_gone_and_program_ended_s": times}
            elif part == "ai":
                got = run(fresh("ai", True), "ai", films["1080p, 24 fps"], films["4K, 24 fps"], 72)
            result[part] = got
            print(json.dumps({part: got}, indent=1), flush=True)
            a.out.parent.mkdir(parents=True, exist_ok=True)
            a.out.write_text(json.dumps(result, indent=1), "utf-8")
    finally:
        shutil.rmtree(base, ignore_errors=True)
    print("FINISHED", flush=True)
    return 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["--part"]:
        import cleanframe  # noqa: F401

        globals()[sys.argv[2]](*sys.argv[3:])
    else:
        sys.exit(main())
