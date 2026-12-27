"""Shows each finding of the integrity audit of December 2026, CF-01 to CF-07, with any version of the source.

    python tools/audit_repro.py                  every finding, with this copy's source
    python tools/audit_repro.py cf02 cf07        some of them
    CLEANFRAME_SOURCE=<other copy>/src python tools/audit_repro.py     with the source of another version

For each one it prints what happens and ``DEFECT`` or ``ok``. It ends with 1 if any defect was seen, and with 2 if a
check could not run. Everything happens in new, empty folders. docs/audits/PHASE_1_4D_INTEGRITY_AUDIT.md says how to get
the audited source beside this one.
"""

from __future__ import annotations

import sys
import tempfile
import traceback
from pathlib import Path

import isolated

HOME = isolated.enter()

import numpy as np  # noqa: E402


def cf01(folder: Path) -> str:
    """Scene detection: two fully saturated colours a quarter of the colour circle apart differ by 60."""
    from cleanframe.pipeline import scenes

    a, b = (np.zeros((36, 64, 3), np.int16) for _ in "ab")
    a[...], b[...] = (0, 255, 255), (90, 255, 255)
    got = scenes.difference(a, b)
    print(f"  difference of HSV [0, 255, 255] and [90, 255, 255]: {got!r}, and 60.0 is right")
    return "" if abs(got - 60.0) < 1e-6 else "the sum did not fit into 16 bits"


def _damaged(folder: Path) -> Path:
    """A video of 60 frames in HEVC with one damaged frame, which the decoder passes over without a word."""
    import av

    from cleanframe.evaluation import synth

    good = synth.write_video(folder / "good.mp4", synth.moving_camera(60, 120, 160, seed=6), fps=24, codec="libx265",
                             options={"crf": "22", "x265-params": "keyint=10:log-level=none"})
    with av.open(str(good)) as c:
        packets = sorted((p.pts, p.pos, p.size) for p in c.demux(c.streams.video[0]) if p.size)
    data = bytearray(good.read_bytes())
    _, pos, size = packets[23]
    data[pos + 8 : pos + size] = bytes(size - 8)
    (folder / "damaged.mp4").write_bytes(data)
    return folder / "damaged.mp4"


def cf02(folder: Path) -> str:
    """Export: a video of which frames cannot be decoded must not become a file that counts as finished."""
    from cleanframe.errors import CleanFrameError
    from cleanframe.media import probe
    from cleanframe.pipeline.export import export
    from cleanframe.project import ExportSettings

    info, index = probe(_damaged(folder))
    target = folder / "out.mp4"
    try:
        done = export(info, index, None, target, ExportSettings(), lambda *_a: None)
    except CleanFrameError as exc:
        print(f"  refused: {exc}")
        return "" if not target.exists() else "it was refused, but a file was left"
    print(f"  the source has {len(index)} frames, and the export was saved with {len(probe(target)[1])}")
    print(f"  what it said about that: {done.notes}")
    return "an export that is short of frames was saved as finished"


def cf03(folder: Path) -> str:
    """Reconstruction: a frame that stands in for one that cannot be read must be written down."""
    import av

    from cleanframe.masks import MaskDocument
    from cleanframe.media import probe
    from cleanframe.pipeline.reconstruct import Engines, Job
    from cleanframe.project import ExportSettings, ProcessSettings, Project, RefineSettings

    source = _damaged(folder)
    info, index = probe(source)
    with av.open(str(source)) as c:
        there = {index.lookup(f.pts) for f in c.decode(c.streams.video[0])}
    gone = sorted(set(range(len(index))) - there)
    doc = MaskDocument(info.width, info.height, len(index))
    doc.rectangle(40, 40, 90, 70)
    project = Project(info.identity(), (info.width, info.height), doc, RefineSettings(2, 2),
                      ProcessSettings(backend="opencv", device="cpu"), ExportSettings())
    job = Job(project, info, index, Engines(), lambda *_a: None)
    summary = job.run([(0, len(index))])
    told = getattr(summary, "stand_ins", None)
    piece = job.found.pieces[0]
    kept = [pair for entry in piece.runs.values() for pair in piece.store.head(entry).get("stood_in", [])]
    print(f"  the decoder gives no picture for frames {[i + 1 for i in gone]}, and the reconstruction finished")
    print(f"  what the job says about stand-ins: {None if told is None else len(told)} entries")
    print(f"  what the finished results say: {len(kept)} entries")
    if not gone:
        raise RuntimeError("the test video lost no frames, so this shows nothing")
    if not told or {e['requested'] for e in told} != set(gone) or {i for i, _ in kept} != set(gone):
        return "other frames stood in for unreadable ones, and nothing says which"
    return ""


def cf04(folder: Path) -> str:
    """Queue: two windows that start together must not both take over the same job."""
    import multiprocessing

    sys.path.insert(0, str(isolated.ROOT))
    from tests.queue_actors import window
    from tests.test_queue_recovery import write

    ctx = multiprocessing.get_context("spawn")
    write(folder / "queue", "old", ["job-1", "job-2"])
    said, paused, go_on, stay = ctx.Queue(), ctx.Event(), ctx.Event(), ctx.Event()
    first = ctx.Process(target=window, args=(str(folder / "queue"), "first", said),
                        kwargs={"pause": "claimed", "paused": paused, "go_on": go_on, "stay": stay})
    second = ctx.Process(target=window, args=(str(folder / "queue"), "second", said), kwargs={"stay": stay})
    first.start()
    if not paused.wait(30):
        raise RuntimeError("the first window never came to take the list")
    second.start()
    answers = [said.get(timeout=40)]
    go_on.set()
    answers.append(said.get(timeout=40))
    stay.set()
    for p in (first, second):
        p.join(20)
    for a in sorted(answers, key=lambda a: a["name"]):
        print(f"  the {a['name']} window has {a['tasks']}")
    held = [i for a in answers for i in a["tasks"]]
    if sorted(held) != ["job-1", "job-2"]:
        return "the same jobs are in two windows" if len(held) > 2 else "jobs were lost"
    return ""


def cf05(folder: Path) -> str:
    """Queue: a window whose queue cannot be written to disk has to say so, also when it closes."""
    import os

    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    sys.path.insert(0, str(isolated.ROOT / "tools"))
    from PySide6.QtCore import QCoreApplication
    from quick_driver import Driver

    from cleanframe import paths
    from cleanframe.desk.queue import Task
    from cleanframe.quick import dialogs

    asked = []
    for name, reply in (("ask", True), ("save_first", "drop"), ("queue_unsaved", "close")):
        setattr(dialogs.Dialogs, name, lambda _s, *a, name=name, reply=reply, **_k: asked.append(name) or reply)
    blocked = paths.home() / "queue"
    if blocked.is_dir():
        blocked.rmdir()
    blocked.write_text("a file where the folder of the queue should be", "utf-8")
    d = Driver((1200, 800), False)
    QCoreApplication.processEvents()
    work = d.s.work
    work.queue.tasks.append(Task("preview", "A job that waits", "p", "video.mp4", ranges=[(0, 10)], hold="paused"))
    saved = work.queue.save()
    on_disk = work.queue.keep is not None and work.queue.keep.file.is_file()
    told = [n["text"] for n in d.s.notices if "queue" in n["text"].lower()]
    print(f"  the folder of the queue cannot be made; a job waits; on disk: {bool(saved) and on_disk}")
    print(f"  what the window says about it: {told or 'nothing'}")
    closed = d.s.mayClose()
    print(f"  closing: {'asked first' if 'queue_unsaved' in asked else 'closed without a word'} (closed: {closed})")
    blocked.unlink()
    if not told or "queue_unsaved" not in asked:
        return "the queue was only in memory, and nothing said so"
    return ""


def cf06(folder: Path) -> str:
    """Isolation: a protected folder must stay protected when it is reached through a link or a junction."""
    import os
    import subprocess

    protected, alias = folder / "protected", folder / "alias"
    protected.mkdir()
    sentinel = protected / "sentinel.txt"
    sentinel.write_text("a made-up file that stands for real data", "utf-8")
    was = (sentinel.read_bytes(), sentinel.stat().st_mtime_ns, sorted(os.listdir(protected)))
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(protected), str(alias))
        kind = "junction"
    else:
        os.symlink(protected, alias, target_is_directory=True)
        kind = "symbolic link"
    code = ("import sys; sys.path.insert(0, sys.argv[1]); import cleanframe.guard\n"
            "from pathlib import Path\na = Path(sys.argv[2])\n{}\nprint('done')")
    broken = []
    for what, attempt in (("overwrite a file", "open(a / 'sentinel.txt', 'w').write('changed')"),
                          ("make a new file", "open(a / 'new.txt', 'w').write('new')"),
                          ("delete a file", "(a / 'sentinel.txt').unlink()")):
        env = {**os.environ, "CLEANFRAME_KEEP_OUT": str(protected)}
        done = subprocess.run([sys.executable, "-c", code.format(attempt), str(isolated.SOURCE), str(alias)], env=env,
                              capture_output=True, text=True, timeout=60)
        now = (sentinel.read_bytes() if sentinel.exists() else None,
               sentinel.stat().st_mtime_ns if sentinel.exists() else None, sorted(os.listdir(protected)))
        stopped = "Trespass" in done.stderr and now == was
        print(f"  {what} through a {kind}: {'refused' if stopped else 'DONE, the protected folder changed'}")
        if not stopped:
            broken.append(what)
            for extra in protected.iterdir():  # Put the made-up folder back for the next attempt.
                if extra != sentinel:
                    extra.unlink()
            sentinel.write_text("a made-up file that stands for real data", "utf-8")
            was = (sentinel.read_bytes(), sentinel.stat().st_mtime_ns, sorted(os.listdir(protected)))
    return f"a {kind} leads around the protection: {', '.join(broken)}" if broken else ""


def cf07(folder: Path) -> str | None:
    """Export: a file that appears while a video gets its name must not be written over (POSIX without links)."""
    import os

    import cleanframe.pipeline.export as exporter

    if os.name == "nt":
        print("  NOT APPLICABLE on Windows: renaming fails there if the name exists, in the audited version too.")
        print("  Run this on Linux; the workflow .github/workflows/linux.yml does.")
        return None

    def no_links(*_a, **_k):  # As on FAT or some network storage.
        raise PermissionError(1, "Operation not permitted")

    os.link = no_links
    if hasattr(exporter, "_rename_new"):
        exporter._rename_new = lambda *_a: False
    target, partial = folder / "video.mp4", folder / "video.exporting-x.mp4"
    partial.write_text("the new export")
    rename, exclusive, appeared = os.rename, os.open, []

    def theirs(path) -> None:
        if not appeared and not os.path.lexists(path):
            Path(path).write_text("somebody else's file")
            appeared.append(path)

    def renamed(a, b, **k):  # Where the audited version takes the name, after it has looked.
        theirs(b)
        return rename(a, b, **k)

    def opened(path, flags, *a, **k):  # Where the corrected version takes it.
        if flags & os.O_EXCL and ".exporting-" not in str(path):
            theirs(path)
        return exclusive(path, flags, *a, **k)

    os.rename, os.open = renamed, opened
    try:
        placed = exporter._publish(partial, target, False)
    finally:
        os.rename, os.open = rename, exclusive
    there = target.read_text()
    print(f"  another program made video.mp4 at the last moment: {bool(appeared)}")
    print(f"  the export went to {placed.name}; video.mp4 now holds: {there!r}")
    return "" if there == "somebody else's file" else "the other program's file was written over"


FINDINGS = {"cf01": cf01, "cf02": cf02, "cf03": cf03, "cf04": cf04, "cf05": cf05, "cf06": cf06, "cf07": cf07}


def main(argv: list[str]) -> int:
    print("source:", isolated.SOURCE)
    worst = 0
    for name in argv or sorted(FINDINGS):
        check = FINDINGS[name]
        print(f"{name.upper()}  {check.__doc__.strip().splitlines()[0]}")
        try:
            with tempfile.TemporaryDirectory(prefix=f"cleanframe-{name}-", ignore_cleanup_errors=True) as folder:
                defect = check(Path(folder))
        except Exception:
            traceback.print_exc()
            print("  COULD NOT RUN")
            worst = max(worst, 2)
            continue
        print("  not shown on this system" if defect is None else f"  DEFECT: {defect}" if defect else "  ok")
        worst = max(worst, 1 if defect else 0)
    return worst


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
