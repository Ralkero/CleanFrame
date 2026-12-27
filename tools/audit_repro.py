"""Shows each finding of the two integrity audits of December 2026, CF-01 to CF-14, with any version of the source.

    python tools/audit_repro.py                  every finding, with this copy's source
    python tools/audit_repro.py cf02 cf07        some of them
    CLEANFRAME_SOURCE=<other copy>/src python tools/audit_repro.py     with the source of another version

For each one it prints what happens and ``DEFECT`` or ``ok``. It ends with 1 if any defect was seen, and with 2 if a
check could not run. Everything happens in new, empty folders. docs/audits/PHASE_1_4D_INTEGRITY_AUDIT.md and
PHASE_1_4D_1_CORRECTIVE_AUDIT.md say how to get the audited sources beside this one: e62e76e for CF-01 to CF-07, 427ebd2
for CF-08 to CF-14.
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


# -- the second audit, of commit 427ebd2: CF-08 to CF-14
def _project(folder: Path, frames: int = 24, damaged: bool = False):
    """A made-up video with one painted area, as a project."""
    from cleanframe.evaluation import synth
    from cleanframe.masks import MaskDocument
    from cleanframe.media import probe
    from cleanframe.project import ExportSettings, ProcessSettings, Project, RefineSettings

    folder.mkdir(parents=True, exist_ok=True)
    source = _damaged(folder) if damaged else synth.write_video(
        folder / "video.mp4", synth.moving_camera(frames, 120, 160, seed=6), fps=24)
    info, index = probe(source)
    doc = MaskDocument(info.width, info.height, len(index))
    doc.rectangle(40, 40, 90, 70)
    return Project(info.identity(), (info.width, info.height), doc, RefineSettings(2, 2),
                   ProcessSettings(backend="opencv", device="cpu"), ExportSettings()), info, index


def _qt():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QCoreApplication

    return QCoreApplication.instance() or QCoreApplication([])


def cf08(folder: Path) -> str:
    """Queue: "saved, nothing at risk" must mean that each job's copy of the project is with the list on disk."""
    import io
    import shutil

    _qt()
    from cleanframe.desk.keep import Keep
    from cleanframe.desk.queue import Queue, Task

    project, _, _ = _project(folder / "in")
    place, temporary = folder / "queue", folder / "temporary"
    opening = io.open

    def refused(file, mode="r", *a, **k):  # The folder of the queue takes the small list, and no larger file.
        if "b" in mode and mode != "rb" and not isinstance(file, int) and Path(file).parent == place and \
                ".cleanframe" in Path(file).name + ".cleanframe" * Path(file).name.endswith(".part"):
            raise OSError(28, "No space left on device")  # A project, under its name or while it is written.
        return opening(file, mode, *a, **k)

    io.open = refused
    try:
        q = Queue(None, temporary, Keep(place))
        task = q.add(Task("preview", "A job that waits", project.id, "video.mp4", ranges=[(0, 10)]), project)
        saved = q.save()
        said = q.persistence()
        before_closing = q.save_for_closing()
        still = q.persistence()
        closed = q.close()
    finally:
        io.open = opening
    print(f"  the copy of the project could only be made in a temporary folder: {task.file.parent != place}")
    print(f"  saving the list: {saved}; the queue says: state {said['state']!r}, jobs at risk: {said['at_risk']}")
    print(f"  before closing: saved {before_closing}, at risk {still['at_risk']}; closing: saved {closed}")
    shutil.rmtree(temporary)  # What the system does with temporary files, sooner or later.
    again = Queue(None, folder / "temporary-2", Keep(place))
    back = again.tasks[0] if again.tasks else None
    print(f"  in a new window: {back.state if back else 'no job'}" +
          (f", “{back.error}”" if back and back.error else ""))
    again.close()
    promised = said["state"] == "saved" and not said["at_risk"] and before_closing and closed
    lost = back is None or back.state == "failed"
    if task.file.parent == place:
        raise RuntimeError("the copy of the project was written to the folder of the queue, so this shows nothing")
    if promised and lost:
        return "the queue was called saved with nothing at risk, and the job cannot go on after a restart"
    return ""


def cf09(folder: Path) -> str:
    """Reconstruction: a result made with a stand-in frame must not be used again where that is not allowed."""
    from cleanframe.pipeline.reconstruct import Engines, Job

    problems = []
    # 1. A quick check of one frame, kept with the note that another frame stood in for one. Then "only from frames
    #    that can be read" is switched on and the same frame is checked again.
    project, info, index = _project(folder / "a")
    job = Job(project, info, index, Engines(), lambda *_a: None)
    job.run([(5, 6)], quick=True)
    piece = job.found.pieces[0]
    piece.look_up(job.found.cuts)
    draft = piece.quick[-1]
    pixels = piece.drafts.read(draft, 5, piece.count)
    head = dict(piece.drafts.head(draft))
    draft.path.unlink()
    for name in ("format", "lengths", "sums", "count"):
        head.pop(name, None)
    piece.drafts.write(draft.window, 5, [pixels], draft.neighbours, {**head, "stood_in": [[5, 4]],
                                                                    "stood_reason": "made up for this check"})
    project.process.strict_input = True
    strict = Job(project, info, index, Engines(), lambda *_a: None)
    done = strict.run([(5, 6)], quick=True)
    print(f"  quick check kept with a stand-in; strict input on; same frame again: made {done.frames_rendered}, "
          f"used again {done.frames_reused}, said: {done.message!r}")
    if done.frames_reused and not done.frames_rendered:
        problems.append("a quick check with a stand-in was used again although stand-ins are switched off")
    # 2. A finished result with a stand-in one frame away. The limit is then lowered to none, and the same frames
    #    are asked for again, without asking to make them again.
    from cleanframe.errors import CleanFrameError

    project, info, index = _project(folder / "b", damaged=True)
    first = Job(project, info, index, Engines(), lambda *_a: None).run([(0, len(index))])
    far = max((e["distance"] for e in first.stand_ins), default=0)
    project.process.stand_in_limit = 0
    try:
        second = Job(project, info, index, Engines(), lambda *_a: None).run([(0, len(index))])
        print(f"  a result with a stand-in {far} away; the limit lowered to 0; asked again: made "
              f"{second.frames_rendered}, used again {second.frames_reused}")
        if far and not second.frames_rendered:
            problems.append("a result whose stand-in is farther away than now allowed was used again")
    except CleanFrameError as exc:
        print(f"  a result with a stand-in {far} away; the limit lowered to 0; asked again: refused, “{exc}”")
    if not far:
        raise RuntimeError("the test video lost no frames, so this shows nothing")
    return "; ".join(problems)


def cf10(folder: Path) -> str | None:
    """Export: a finished video is never lost, and never written over another file, when its name cannot be given."""
    import os

    import cleanframe.pipeline.export as exporter
    from cleanframe.errors import CleanFrameError
    from cleanframe.project import ExportSettings

    problems = []
    # 1. Every name is taken (here: by pretending). The video is finished and checked at that moment.
    _, info, index = _project(folder / "in")
    out = folder / "out"
    out.mkdir()
    place = exporter._place

    def taken(partial, target):
        raise FileExistsError(17, "File exists", str(target))

    exporter._place = taken
    try:
        exporter.export(info, index, None, out / "video.mp4", ExportSettings(), lambda *_a: None, replace=False)
        raise RuntimeError("the export found a name although none was free")
    except CleanFrameError as exc:
        print(f"  no free name: “{exc}”")
    finally:
        exporter._place = place
    left = [p.name for p in out.iterdir() if p.stat().st_size > 1000]
    print(f"  what is left of the finished video: {left or 'nothing'}")
    if not left:
        problems.append("the finished video was deleted when no name could be given")
    # 2. No link and no renaming that refuses: another program puts its file there after CleanFrame has looked.
    if os.name == "nt":
        print("  The second part cannot happen on Windows, where renaming refuses an existing name. Linux shows it.")
        return "; ".join(problems)
    link, rename, stat, plain, sync = os.link, os.rename, os.lstat, os.stat, os.fsync
    target, partial = folder / "theirs" / "video.mp4", folder / "theirs" / "video.exporting-x.mp4"
    target.parent.mkdir()
    partial.write_bytes(b"the new export" * 100)
    looked, swapped = [], []

    def no_links(*_a, **_k):
        raise PermissionError(1, "Operation not permitted")

    def swap() -> None:  # Somebody else's file takes the name.
        if not swapped:
            # Said first: removing and opening look at the name themselves (the guard of the test environment asks
            # where a path leads), and that comes back here.
            swapped.append(1)
            os.unlink(target)
            fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, b"somebody else's file")
            os.close(fd)

    def looking(path, *a, **k):
        found = stat(path, *a, **k)
        if Path(path) == target:
            looked.append(1)
            swap()  # Right after CleanFrame has seen that the name is its own.
        return found

    def renaming(a, b, *more, **k):
        if Path(b) == target and target.exists():
            swap()
        return rename(a, b, *more, **k)

    def looking_plain(path, *a, **k):  # The corrected version looks this way, at the end of its copy …
        if not isinstance(path, int) and Path(path) == target and k.get("follow_symlinks") is False:
            swap()
        return plain(path, *a, **k)

    def syncing(handle):  # … and this is in the middle of it: the name is taken and the video written.
        if target.exists():
            swap()
        return sync(handle)

    os.link, os.lstat, os.rename, os.stat, os.fsync = no_links, looking, renaming, looking_plain, syncing
    if hasattr(exporter, "_rename_new"):
        exporter._rename_new = lambda *_a: False
    try:
        placed = exporter._publish(partial, target, False)
        print(f"  the export went to {Path(placed).name}")
    except (CleanFrameError, OSError) as exc:
        print(f"  the export was not given a name: {exc}")
    finally:
        os.link, os.lstat, os.rename, os.stat, os.fsync = link, stat, rename, plain, sync
    there = target.read_bytes() if target.exists() else b""
    print(f"  another program's file took the name after it was looked at: {bool(swapped)}; "
          f"it now holds {there[:24]!r}")
    if not swapped:
        problems.append("the other program never got its turn, so nothing was shown")
    elif there != b"somebody else's file":
        problems.append("another program's file was written over")
    kept = [p for p in target.parent.iterdir() if p.read_bytes() == b"the new export" * 100]
    if not kept:
        problems.append("the finished video is gone")
    return "; ".join(problems)


def cf11(folder: Path) -> str:
    """Queue: two requests are the same job only if they would do the same."""
    _qt()
    from dataclasses import replace

    from cleanframe.desk.keep import Keep
    from cleanframe.desk.queue import Queue, Task

    project, _, _ = _project(folder / "in")
    q = Queue(None, folder / "temporary", Keep(folder / "queue"))
    target = str(folder / "out.mp4")

    def ask(**more):
        return Task("export", "Export", project.id, "video.mp4", ranges=[(0, 24)], target=target, **more)

    problems = []
    first = q.add(ask(recover=True, replace=True), project)
    second = q.add(ask(recover=False, replace=False), project)
    print(f"  an export that may leave frames out and replace a file is queued; one that may do neither is asked "
          f"for: {'taken for the same job' if second is first else 'a job of its own'}")
    if second is first:
        problems.append("a request without permissions was merged into one that has them")
    other = replace(project, export=replace(project.export, quality="smaller"))
    third = q.add(ask(recover=True, replace=True), other)
    print("  the same again with another quality setting: "
          f"{'taken for the same job' if third is first else 'a job of its own'}")
    if third is first:
        problems.append("a request with another quality was merged")
    same = q.add(ask(recover=True, replace=True), project)
    print(f"  exactly the same again: {'the same job' if same is first else 'a second job'}")
    q.close()
    return "; ".join(problems)


def cf12(folder: Path) -> str:
    """Reports: what a report says about an export is never better than what the export itself found."""
    _qt()
    import av

    import cleanframe.pipeline.export as exporter
    from cleanframe.desk import report as reports
    from cleanframe.desk.queue import Task
    from cleanframe.pipeline.diagnostics import collect
    from cleanframe.project import ExportSettings

    _, info, index = _project(folder / "in", 12)
    real, state, problems = exporter._decoded, {}, []

    def task_of(done) -> Task:
        from dataclasses import asdict

        made = asdict(done)
        t = Task("export", "Export", "p", "video.mp4", ranges=[(0, len(index))], target=done.path, clean=False,
                 recover=True)
        t.state, t.reply = "done", {**made, "diagnostics": collect("export", info, index, [(0, len(index))],
                                                                  export=made)}
        return t

    def check(report, key):
        return next((c for c in report["checks"] if c["key"] == key), {"state": "absent", "detail": ""})

    # 1. A piece of the file is refused by the decoder, and every frame comes all the same.
    def refuse_one(packet):
        frames = real(packet)
        if not frames and not state.get("done"):
            state["done"] = True
            raise av.error.InvalidDataError(1094995529, "Invalid data found when processing input")
        return frames

    exporter._decoded = refuse_one
    try:
        done = exporter.export(info, index, None, folder / "a.mp4", ExportSettings(), lambda *_a: None, recover=True)
    finally:
        exporter._decoded = real
    if not state.get("done"):
        raise RuntimeError("the decoder gave a picture for every piece, so nothing could be refused")
    report = reports.make(task_of(done))
    said = check(report, "recovery")
    print(f"  a refused piece, all {done.frames} frames there: the export says {done.integrity['state']!r}; "
          f"the report says {report['state']!r}, and about recovery: {said['state']!r}, “{said['detail']}”")
    if done.integrity["state"] != "passed" and report["state"] == "passed":
        problems.append("the report says passed where the export says " + done.integrity["state"])
    # 2. One frame cannot be read and is left out.
    lost = len(index) // 2
    exporter._decoded = lambda packet: [f for f in real(packet) if index.lookup(f.pts) != lost]
    try:
        done = exporter.export(info, index, None, folder / "b.mp4", ExportSettings(), lambda *_a: None, recover=True)
    finally:
        exporter._decoded = real
    report = reports.make(task_of(done))
    import re

    def claims_all(c: dict) -> bool:
        """Whether a check says that the frames of the video are all in the file: by its title (as the audited
        version had it, or speaking of the frames asked for), or by counting fewer than were asked for and passing."""
        title = c["title"].lower()
        short = any(int(a) < int(b) == len(index) for a, b in re.findall(r"(\d+) of (\d+)", c["detail"]))
        return title == "every frame is in the file" or "asked for" in title or short

    passing = [f"“{c['title']}”: {c['detail']}" for c in report["checks"] if c["state"] == "passed" and claims_all(c)]
    telling = [c["title"] for c in report["checks"] if c["state"] != "passed" and "not in the file"
               in c["detail"]]
    print(f"  {done.frames} of {len(index)} frames in the file; checks called passed that speak of every frame of "
          f"the video: {passing or 'none'}; checks that say a frame is missing and do not pass: {telling or 'none'}")
    if passing:
        problems.append("a check that every frame is in the file is called passed with a frame missing")
    if not telling:
        problems.append("no check says that a frame is missing")
    return "; ".join(problems)


def _odd_times(path: Path, times: list[int]) -> Path:
    """A real file whose pictures have these times, in this order of storing. Checked with a plain decoder."""
    from fractions import Fraction

    import av

    with av.open(str(path), "w") as c:
        s = c.add_stream("mpeg4", rate=24)
        s.width, s.height, s.pix_fmt = 160, 120, "yuv420p"
        s.codec_context.max_b_frames = 0
        packets = []
        for k in range(len(times)):
            f = av.VideoFrame.from_ndarray(np.full((120, 160, 3), (30 + k * 40) % 256, np.uint8), format="rgb24")
            f.pts, f.time_base = k, Fraction(1, 24)
            packets += s.encode(f)
        packets += s.encode(None)
        for k, packet in enumerate(packets):
            packet.pts, packet.dts = times[k], k - len(times)
            c.mux(packet)
    return path


def cf13(folder: Path) -> str:
    """Timing: pictures that share a time, or come out of order, must not vanish from what is known of a file."""
    import av

    from cleanframe.media import probe

    problems = []
    for name, times, what in (("twice.mkv", [0, 1, 1, 2], "two pictures with the same time"),
                              ("swapped.mkv", [0, 2, 1, 3], "pictures that the decoder gives out of order")):
        path = _odd_times(folder / name, times)
        with av.open(str(path)) as c:
            plain = [f.pts for f in c.decode(c.streams.video[0])]
        info, index = probe(path)
        audit = getattr(index, "audit", None)
        told = [w for w in info.warnings if "time" in w.lower()]
        print(f"  {what}: a plain decoder gives {plain}; CleanFrame's list of frames: {index.pts.tolist()}")
        print(f"    what it keeps about that: {audit if audit is not None else 'nothing'}; warnings: {len(told)}")
        odd = len(set(plain)) != len(plain) or plain != sorted(plain)
        if not odd:
            raise RuntimeError("writing the file put the times right, so this shows nothing")
        known = audit is not None and (audit.get("duplicate") or audit.get("out_of_order"))
        if not known:
            problems.append(f"{what} left no trace")

    # And an export that the missing knowledge lets through: the pictures of such a video, copied as they are.
    from cleanframe.errors import CleanFrameError
    from cleanframe.pipeline.export import export
    from cleanframe.project import ExportSettings

    path = _odd_times(folder / "twice-long.mkv", [0, 1, 2, 3, 4, 5, 5, 6, 7, 8, 9, 10])
    info, index = probe(path)
    out = folder / "copied.mkv"
    try:
        done = export(info, index, None, out, ExportSettings(encoder="copy"), lambda *a, **k: None, recover=True)
    except CleanFrameError as exc:
        print(f"  copying the pictures of a video with one time twice: refused ({str(exc)[:90]}…)")
    else:
        with av.open(str(out)) as c:
            stored = [p.pts for p in c.demux(c.streams.video[0]) if p.size]
        said = done.integrity
        print(f"  copying the pictures of a video with one time twice: “{said['state']}”, the record says "
              f"{said['written']} frames written, the file stores {len(stored)} pictures at {len(set(stored))} times; "
              f"checks: {said['checks']}")
        if len(stored) != said["written"] or len(set(stored)) != len(stored):
            problems.append("an export passed its checks with a picture more than its record says, at the time of "
                            "another one")
    return "; ".join(problems)


def cf14(folder: Path) -> str:
    """Visual regression: a comparison that was asked for and compared nothing is not a success."""
    import json
    import os
    import subprocess

    tool = isolated.SOURCE.resolve().parent / "tools" / "visual_regression.py"
    if not tool.is_file():
        tool = isolated.ROOT / "tools" / "visual_regression.py"
    baseline = folder / "other.json"
    baseline.write_text(json.dumps({"format": 1, "about": {}, "cases": [
        {"scenario": "something_else", "engine": "opencv", "size": [180, 320], "device": "cpu", "psnr": 99.0,
         "ssim": 1.0, "error": 0.0, "edge_error": 0.0, "flicker": 0.0, "cut_leak_percent": 0.0}]}), "utf-8")
    done = subprocess.run([sys.executable, str(tool), str(folder / "out"), "--scenarios", "flat_colour", "--engines",
                           "opencv", "--sizes", "180p", "--frames", "8", "--baseline", str(baseline)],
                          env=dict(os.environ), capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=600)
    lines = [x for x in done.stdout.splitlines() if "baseline" in x.lower()]
    print(f"  one case against a baseline that has no such case: exit code {done.returncode}")
    for line in lines[:4]:
        print(f"    {line.strip()}")
    if done.returncode == 0:
        return "it ended as a success although nothing was compared"
    if "Traceback" in done.stderr:
        raise RuntimeError(done.stderr[-400:])
    return ""


FINDINGS = {"cf01": cf01, "cf02": cf02, "cf03": cf03, "cf04": cf04, "cf05": cf05, "cf06": cf06, "cf07": cf07,
            "cf08": cf08, "cf09": cf09, "cf10": cf10, "cf11": cf11, "cf12": cf12, "cf13": cf13, "cf14": cf14}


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
