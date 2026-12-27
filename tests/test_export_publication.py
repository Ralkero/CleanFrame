"""CF-10: without leave to replace, CleanFrame never writes over, removes or renames a file that has a name already,
on any way of naming a finished export and at any moment. And a finished export is never thrown away because naming
it failed: it is kept, known for what it is after a restart, and saved later without making anything again.

"Another program" here is another process. Where it acts in the middle of a step, it is started at that very point
of the real code. Its file has contents of its own, compared byte for byte afterwards. Numbers as in the list of the
audit (C01 … C23)."""

import errno
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QCoreApplication, QTimer

import cleanframe.pipeline.export as exporter
from cleanframe.desk.keep import Keep
from cleanframe.desk.queue import DONE, FAILED, INTERRUPTED, RUNNING, Queue
from cleanframe.errors import CleanFrameError
from cleanframe.pipeline.export import _publish
from cleanframe.project import ExportSettings

from .publish_actors import limit
from .test_export_publish import (
    N,
    frames,
    run,
    video,  # noqa: F401
)
from .test_queue import (
    Bench,
    ask,
    end_without_a_word,
    project,  # noqa: F401
)

WINDOWS = os.name == "nt"
THEIRS = b"somebody else's file \x00\x01\x02" * 4000
PublishError = getattr(exporter, "PublishError", CleanFrameError)  # The audited version had no name for it.


@pytest.fixture
def patching():
    """Changes of this test alone, which it can take back in the middle without taking back those of the fixtures."""
    own = pytest.MonkeyPatch()
    yield own
    own.undo()


def ours(n: int = 2_500_000) -> bytes:
    return bytes((i * 7 + 3) % 251 for i in range(4096)) * (n // 4096)


def part(folder: Path, data: bytes | None = None) -> Path:
    file = folder / "video.exporting-abc123.mp4"
    file.write_bytes(ours() if data is None else data)
    return file


def everything(folder: Path) -> dict:
    return {p.name: p.read_bytes() if p.is_file() else None for p in folder.iterdir()}


def other_program(action: str, name: Path) -> int:
    """Another process does something to the name. 0 if it could, 3 if the system refused it."""
    code = textwrap.dedent("""
        import os, sys
        action, name, theirs = sys.argv[1], sys.argv[2], sys.argv[2] + ".theirs"
        data = (b"somebody else's file \\x00\\x01\\x02" * 4000)
        try:
            if action == "replace":      # Their own file, moved onto the name.
                open(theirs, "wb").write(data)
                os.replace(theirs, name)
            elif action == "recreate":   # The file with the name removed, and theirs made in its place.
                os.unlink(name)
                open(name, "wb").write(data)
            elif action == "create":     # The name was free.
                fd = os.open(name, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0))
                os.write(fd, data)
                os.close(fd)
            elif action == "scribble":   # Written into the file that has the name, where it is.
                with open(name, "r+b") as f:
                    f.write(b"X" * 100)
        except (PermissionError, FileExistsError):
            try:
                os.unlink(theirs)
            except OSError:
                pass
            sys.exit(3)
    """)
    return subprocess.run([sys.executable, "-I", "-c", code, action, str(name)], timeout=60).returncode


POINTS = {  # Moments inside the copy, each named by the call that comes next.
    "name taken": ("fstat", "before"),      # The new file exists and is empty.
    "copying": ("write", "before"),         # Before the first block is written.
    "half copied": ("write", "second"),     # Between two blocks.
    "all written": ("fsync", "before"),
    "before reading back": ("lseek", "before"),
    "before the last look": ("stat", "before"),
    "after the last look": ("stat", "after"),  # C04, C05: after whatever was checked, before anything else happens.
    "closing": ("close", "before"),
}


def at(patching, point: str, out: Path, action):
    """Run ``action`` once at this point of copying the video to ``out``."""
    name, when = POINTS[point]
    real, state = getattr(os, name), {"calls": 0, "done": False, "handle": None}
    opening = os.open

    def opened(path, flags, *more, **options):
        handle = opening(path, flags, *more, **options)
        if Path(os.fsdecode(path)) == out and flags & os.O_EXCL:
            state["handle"] = handle
        return handle

    def step(*args, **kwargs):
        mine = (Path(os.fsdecode(args[0])) == out and kwargs.get("follow_symlinks") is False) if name == "stat" \
            else args[0] == state["handle"] and state["handle"] is not None
        if not mine or state["done"]:
            return real(*args, **kwargs)
        state["calls"] += 1
        if when == "second" and state["calls"] < 2:
            return real(*args, **kwargs)
        state["done"] = True
        if when == "after":
            result = real(*args, **kwargs)
            action()
            return result
        action()
        return real(*args, **kwargs)

    patching.setattr(exporter.os, "open", opened)
    patching.setattr(exporter.os, name, step)
    return state


# -- C03 to C07, C10: the way without a step of the system that takes a name only if it is free
@pytest.mark.parametrize("action", ["replace", "recreate"])
@pytest.mark.parametrize("point", list(POINTS))
def test_c04_c05_c06_another_programs_file_is_never_touched(tmp_path, patching, point, action):
    limit("reserve", patching.setattr)
    out, new = tmp_path / "a.mp4", part(tmp_path)
    whole = new.read_bytes()
    did = []
    state = at(patching, point, out, lambda: did.append(other_program(action, out)))
    try:
        placed = _publish(new, out, False)
    except OSError as failed:
        placed = failed
    patching.undo()
    assert state["done"] and did, "the other program did act at that point"
    now = everything(tmp_path)
    if did == [3]:
        # This system did not let it: the file is open here, and Windows lets nobody move or remove an open file.
        assert WINDOWS and placed == out and now == {"a.mp4": whole}
        return
    assert did == [0]
    assert now["a.mp4"] == THEIRS, "their file, every byte, whenever it came"
    if point in ("after the last look", "closing"):
        # They replaced the video after it had its name. That is theirs to do; nothing of theirs was replaced.
        assert placed == out and set(now) == {"a.mp4"}
    else:
        assert placed == tmp_path / "a (2).mp4" and now == {"a.mp4": THEIRS, "a (2).mp4": whole}


@pytest.mark.parametrize("point", ["name taken", "half copied", "before reading back"])
def test_c07_a_file_that_somebody_wrote_into_is_not_called_the_video(tmp_path, patching, point):
    limit("reserve", patching.setattr)
    out, new = tmp_path / "a.mp4", part(tmp_path)
    whole = new.read_bytes()
    did = []
    at(patching, point, out, lambda: did.append(other_program("scribble", out)))
    if point == "name taken":  # What is written there first is written over by the video; nothing is left of it.
        assert _publish(new, out, False) == out
        patching.undo()
        assert did == [0] and everything(tmp_path) == {"a.mp4": whole}
        return
    with pytest.raises(OSError, match="not the video that was written") as caught:
        _publish(new, out, False)
    patching.undo()
    assert did == [0] and caught.value.left == str(out)
    assert everything(tmp_path) == {"a.mp4": b"", new.name: whole}, "the video is whole, where it was"


def test_c03_a_file_that_appears_just_before_the_name_is_taken(tmp_path, patching):
    limit("reserve", patching.setattr)
    out, new = tmp_path / "a.mp4", part(tmp_path)
    whole, opening, did = new.read_bytes(), os.open, []

    def opened(path, flags, *more, **options):
        if Path(os.fsdecode(path)) == out and flags & os.O_EXCL and not did:
            did.append(other_program("create", out))
        return opening(path, flags, *more, **options)

    patching.setattr(exporter.os, "open", opened)
    assert _publish(new, out, False) == tmp_path / "a (2).mp4" and did == [0]
    assert everything(tmp_path) == {"a.mp4": THEIRS, "a (2).mp4": whole}


def test_c10_no_step_here_renames_onto_a_name(tmp_path, patching):
    """What the audit found was a rename after a look. Without leave to replace there is no rename onto the target
    at all where the system cannot refuse a taken name, and no removing of anything by its name."""
    limit("reserve", patching.setattr)
    out, new = tmp_path / "a.mp4", part(tmp_path)
    seen = []
    for name in ("rename", "replace", "unlink", "remove", "link"):
        real = getattr(os, name)
        patching.setattr(exporter.os, name, lambda *a, _n=name, _r=real, **k: (seen.append((_n, *map(str, a[:2]))),
                                                                                 _r(*a, **k))[1])
    assert _publish(new, out, False) == out
    patching.undo()
    assert not [s for s in seen if str(out) in s[1:]], seen
    assert everything(tmp_path) == {"a.mp4": ours()}


# -- C08, C09, C23: which way is taken
@pytest.mark.skipif(WINDOWS, reason="Windows has its own step, which cannot be missing")
@pytest.mark.parametrize("missing", ["renameat2", "links", "both"])
def test_c08_c09_c23_file_systems_without_the_usual_steps(tmp_path, patching, missing):
    used = []
    if missing in ("renameat2", "both"):
        patching.setattr(exporter, "_rename_new", lambda *_a: False)
    if missing in ("links", "both"):
        def refuse(*_a):
            raise OSError(errno.EPERM, os.strerror(errno.EPERM))

        patching.setattr(exporter, "_link", refuse)
    copying = exporter._copy_new
    # Counted when it has made the file: a name that is taken is refused by it too, and tried with a number.
    patching.setattr(exporter, "_copy_new", lambda *a: (copying(*a), used.append("copy"))[0])
    (tmp_path / "a.mp4").write_bytes(THEIRS)
    assert _publish(part(tmp_path), tmp_path / "a.mp4", False).name == "a (2).mp4"
    assert everything(tmp_path) == {"a.mp4": THEIRS, "a (2).mp4": ours()}
    if missing == "both":
        assert used == ["copy"]
    elif missing == "links" and not used:
        pass  # renameat2 did it.
    else:
        assert used in ([], ["copy"])


def test_c23_a_folder_or_a_dead_link_has_the_name(tmp_path, patching):
    limit("reserve", patching.setattr)
    (tmp_path / "a.mp4").mkdir()
    (tmp_path / "a.mp4" / "inside.txt").write_text("theirs")
    if not WINDOWS:
        os.symlink(tmp_path / "nowhere", tmp_path / "a (2).mp4")
    placed = _publish(part(tmp_path), tmp_path / "a.mp4", False)
    assert placed.name == ("a (2).mp4" if WINDOWS else "a (3).mp4") and placed.read_bytes() == ours()
    assert (tmp_path / "a.mp4" / "inside.txt").read_text() == "theirs"
    assert WINDOWS or os.readlink(tmp_path / "a (2).mp4") == str(tmp_path / "nowhere")


# -- C11 to C14: naming fails, and the finished video stays
def kept_of(caught, folder: Path) -> Path:
    error = caught.value
    assert isinstance(error, PublishError) and error.details["publication"] and error.details["target"]
    kept = Path(error.details["kept"])
    assert kept.parent == folder and ".finished-" in kept.name or ".exporting-" in kept.name
    assert frames(kept) == N, "the whole video"
    assert kept.name in error.hint and "Nothing has to be reconstructed or encoded again" in error.hint
    assert error.details["expect"] == exporter.sample(kept) and error.details["result"]["frames"] == N
    return kept


def test_c11_permission_denied(video, tmp_path, patching):  # noqa: F811
    def refuse(partial, out):
        raise PermissionError(13, "Permission denied", str(out))

    patching.setattr(exporter, "_place", refuse)
    with pytest.raises(CleanFrameError, match="could not be saved as “out.mp4”: Permission denied") as caught:
        run(video, tmp_path / "out.mp4", replace=False)
    kept = kept_of(caught, tmp_path)
    assert ".finished-" in kept.name and os.listdir(tmp_path) == [kept.name]
    assert caught.value.details["left"] == ""


def test_c12_the_disk_fills_up_while_the_video_gets_its_name(video, tmp_path, patching):  # noqa: F811
    limit("reserve", patching.setattr)
    (tmp_path / "other.txt").write_text("other")
    out = tmp_path / "out.mp4"

    def full():
        raise OSError(errno.ENOSPC, "No space left on device")

    at(patching, "copying", out, full)
    with pytest.raises(CleanFrameError, match="No space left on device") as caught:
        run(video, out, replace=False)
    patching.undo()
    kept = kept_of(caught, tmp_path)
    assert caught.value.details["left"] == str(out) and "An empty file named “out.mp4” was left" in caught.value.hint
    assert everything(tmp_path) == {"other.txt": b"other", "out.mp4": b"", kept.name: kept.read_bytes()}


def test_c13_a_numbered_name_that_is_taken_as_well(video, tmp_path, patching):  # noqa: F811
    for way in ("usual", "reserve"):
        folder = tmp_path / way
        folder.mkdir()
        for name in ("out.mp4", "out (2).mp4", "out (3).mp4"):
            (folder / name).write_bytes(THEIRS + name.encode())
        if way == "reserve":
            limit("reserve", patching.setattr)
        result = run(video, folder / "out.mp4", replace=False)
        assert Path(result.path) == folder / "out (4).mp4" and frames(result.path) == N
        assert any("out (4).mp4" in note for note in result.notes)
        assert {n: (folder / n).read_bytes() for n in ("out.mp4", "out (2).mp4", "out (3).mp4")} == {
            n: THEIRS + n.encode() for n in ("out.mp4", "out (2).mp4", "out (3).mp4")}
        assert len(os.listdir(folder)) == 4


def test_c14_no_free_name_is_found(video, tmp_path, patching):  # noqa: F811
    """What ended with the finished video removed: every name is taken."""
    tried = []

    def taken(partial, out):
        tried.append(out.name)
        raise FileExistsError(errno.EEXIST, "File exists", str(out))

    patching.setattr(exporter, "_place", taken)
    with pytest.raises(CleanFrameError, match="no free name was found") as caught:
        run(video, tmp_path / "out.mp4", replace=False)
    assert len(tried) == 9999 and tried[0] == "out.mp4" and tried[-1] == "out (9999).mp4"
    kept = kept_of(caught, tmp_path)
    assert os.listdir(tmp_path) == [kept.name]


def test_c02_replacing_was_agreed_to(video, tmp_path, patching):  # noqa: F811
    target = tmp_path / "out.mp4"
    target.write_bytes(THEIRS)
    for way in ("usual", "reserve"):
        if way == "reserve":
            limit("reserve", patching.setattr)
        result = run(video, target, replace=True)
        assert Path(result.path) == target and frames(target) == N and os.listdir(tmp_path) == ["out.mp4"]


# -- C20: saving it later
def reporting():
    said = []

    def report(stage, fraction):
        said.append((stage, fraction))

    report.said = said
    return report


def kept_export(video, folder: Path, patching) -> tuple[Path, dict]:  # noqa: F811
    def refuse(partial, out):
        raise PermissionError(13, "Permission denied", str(out))

    real = exporter._place
    patching.setattr(exporter, "_place", refuse)
    with pytest.raises(PublishError) as caught:
        run(video, folder / "out.mp4", replace=False)
    patching.setattr(exporter, "_place", real)
    return Path(caught.value.details["kept"]), caught.value.details


def no_decoding(patching):
    """From here on, reading or writing a single picture is an error."""
    def never(*_a, **_k):
        raise AssertionError("something was decoded or encoded again")

    for name in ("_encode", "_encode_part", "_copy_all", "_validate"):
        patching.setattr(exporter, name, never)


@pytest.mark.parametrize("where", ["same folder", "another folder"])
def test_c20_a_kept_video_is_saved_without_making_anything_again(video, tmp_path, patching, where):  # noqa: F811
    first = tmp_path / "first"
    first.mkdir()
    kept, details = kept_export(video, first, patching)
    data = kept.read_bytes()
    no_decoding(patching)
    target = (first if where == "same folder" else tmp_path / "second" / "deeper") / "wanted.mp4"
    report = reporting()
    placed = exporter.publish_kept(kept, target, False, report, expect=details["expect"], source=str(video))
    assert placed == target and target.read_bytes() == data and not kept.exists()
    assert report.said[0] == ("Saving the finished video", 0.0) and report.said[-1][1] == 1.0
    assert os.listdir(target.parent) == ["wanted.mp4"]


def test_c20_saving_later_does_not_replace_either(video, tmp_path, patching):  # noqa: F811
    kept, details = kept_export(video, tmp_path, patching)
    data = kept.read_bytes()
    other = tmp_path / "elsewhere"
    other.mkdir()
    (other / "wanted.mp4").write_bytes(THEIRS)
    placed = exporter.publish_kept(kept, other / "wanted.mp4", False, reporting(), expect=details["expect"])
    assert placed.name == "wanted (2).mp4" and placed.read_bytes() == data
    assert (other / "wanted.mp4").read_bytes() == THEIRS and not kept.exists()


def test_c20_saving_later_fails_and_the_video_is_still_kept(video, tmp_path, patching):  # noqa: F811
    kept, details = kept_export(video, tmp_path, patching)
    data = kept.read_bytes()
    other = tmp_path / "elsewhere"

    def refuse(partial, out):
        raise PermissionError(13, "Permission denied", str(out))

    patching.setattr(exporter, "_place", refuse)
    with pytest.raises(PublishError, match="Permission denied") as caught:
        exporter.publish_kept(kept, other / "wanted.mp4", False, reporting(), expect=details["expect"])
    assert Path(caught.value.details["kept"]) == kept and kept.read_bytes() == data
    assert os.listdir(other) == [], "the copy that was made there for nothing is gone again"


def test_c20_a_kept_file_that_was_changed_is_not_saved_as_the_video(video, tmp_path, patching):  # noqa: F811
    kept, details = kept_export(video, tmp_path, patching)
    kept.write_bytes(kept.read_bytes()[:-10] + b"0123456789")
    with pytest.raises(CleanFrameError, match="has been changed since"):
        exporter.publish_kept(kept, tmp_path / "wanted.mp4", False, reporting(), expect=details["expect"])
    assert not (tmp_path / "wanted.mp4").exists()
    with pytest.raises(CleanFrameError, match="would replace your original video"):
        exporter.publish_kept(kept, Path(video), True, reporting(), source=str(video))
    kept.unlink()
    with pytest.raises(CleanFrameError, match="is not there any more"):
        exporter.publish_kept(kept, tmp_path / "wanted.mp4", False, reporting(), expect=details["expect"])


# -- the queue and the engine's own code, together
class Direct:
    """The engine's operations, run in this process: the real code of the worker, so that a fault can be put in."""

    def __init__(self):
        from cleanframe.worker import Worker

        self.hardware, self.process, self.ops, self.worker = {"gpu": "None"}, object(), [], Worker(lambda m: None)

    def busy(self):
        return False

    def control(self, what):
        pass

    def request(self, op, *, done, failed, event=None, status=None, cancelled=None, **message):
        self.ops.append(op)
        job = SimpleNamespace(details={})
        report = reporting()
        report.status, report.rested = (lambda **_about: None), 0.0
        report.event = lambda **data: event(data)

        def work():
            try:
                reply = getattr(self.worker, "do_" + op)(message, report)
            except CleanFrameError as exc:
                job.details = exc.details
                failed(str(exc), exc.hint)
            else:
                done(reply)

        QTimer.singleShot(0, work)
        return job


@pytest.fixture
def bench(tmp_path, desk, clip, make_project):
    desk()
    made, _, _ = make_project(clip)
    made.process.device = "cpu"

    def start(engine=None):
        return Queue(engine or Direct(), tmp_path / "window", Keep(tmp_path / "queue"))

    start.project, start.folder = made, tmp_path / "queue"
    return start


def settle(q, seconds: float = 120.0):
    import time

    end = time.monotonic() + seconds
    while (q.running() or q.ready()) and time.monotonic() < end:
        QCoreApplication.processEvents()
    assert not q.running(), "still working"


def runs(folder: Path) -> dict:
    return {str(p): p.stat().st_mtime_ns for p in Path(os.environ["CLEANFRAME_RESULTS"]).rglob("*.run")}


def test_c20_the_queue_saves_a_kept_export_elsewhere_and_no_ai_runs(bench, tmp_path, patching):
    out = tmp_path / "out"
    out.mkdir()
    q = bench()

    def refuse(partial, target):
        raise PermissionError(13, "Permission denied", str(target))

    patching.setattr(exporter, "_place", refuse)
    task = q.add(ask(bench.project, "export", [(0, 12)], target=str(out / "film.mp4"), replace=False), bench.project)
    settle(q)
    assert task.state == FAILED and "could not be saved as “film.mp4”: Permission denied" in task.error
    kept = Path(task.finished["file"])
    assert ".finished-" in kept.name and kept.is_file() and kept.name in task.hint
    assert task.details == {"kept": str(kept), "target": str(out / "film.mp4"), "publication": True,
                            "reason": "Permission denied", "left": ""}
    summary = task.finished["summary"]
    record = task.finished["diagnostics"]["export"]["integrity"]
    assert summary["frames_rendered"] == 12 and record["publication"] == {
        "state": "kept", "kept_name": kept.name, "reason": "Permission denied"}
    assert record["checks"]["publication"] == "failed" and record["state"] == "failed"
    assert {v for k, v in record["checks"].items() if k != "publication"} <= {"passed", "not applicable"}, \
        "what was checked of the file stands; that it has no name is a failure of its own"
    made, whole = runs(tmp_path), kept.read_bytes()
    assert made, "the AI did run for it, once"
    assert q.save() and json.loads(q.keep.file.read_text("utf-8"))["tasks"][0]["finished"]["file"] == str(kept)

    # Trying again while it still cannot be named: it is kept as it is, and nothing is made.
    no_decoding(patching)
    q.retry(task.id)
    settle(q)
    assert task.state == FAILED and q.engine.ops == ["export", "publish"] and kept.read_bytes() == whole
    assert Path(task.finished["file"]) == kept and task.finished["summary"] == summary

    # Another name, in another folder.
    patching.undo()
    no_decoding(patching)
    wanted = tmp_path / "elsewhere" / "wanted.mp4"
    wanted.parent.mkdir()
    q.redirect(task, str(wanted), False)
    settle(q)
    assert task.state == DONE and q.engine.ops == ["export", "publish", "publish"], task.error
    assert wanted.read_bytes() == whole and not kept.exists() and task.finished == {}
    assert task.reply["path"] == str(wanted) and task.reply["published_later"] and task.reply["frames"] == 12
    assert task.reply["summary"] == summary and any("only saved now" in note for note in task.reply["notes"])
    for record in (task.reply["integrity"], task.reply["diagnostics"]["export"]["integrity"]):
        assert record["publication"] == {"state": "published", "name": "wanted.mp4", "asked": "wanted.mp4",
                                         "later": True}
        assert record["checks"]["publication"] == "passed" and record["state"] == "passed"
    assert task.reply["diagnostics"]["export"]["file"] == "wanted.mp4"
    assert runs(tmp_path) == made, "no result was made or touched again"


# -- C17 to C19: the window ends in the middle
def export_that_dies(video, target: Path, where: str) -> int:  # noqa: F811
    """A real process that exports, and ends without a word at one point."""
    code = textwrap.dedent(f"""
        import os, sys
        from pathlib import Path
        import cleanframe.pipeline.export as exporter
        from cleanframe.media import probe
        from cleanframe.project import ExportSettings
        where, said = {where!r}, Path({str(target) + ".said"!r})
        if where == "before naming":
            exporter._publish = lambda *a: os._exit(7)
        elif where == "after naming":
            real = exporter._publish
            exporter._publish = lambda *a: (real(*a), os._exit(7))
        elif where == "before tidying":   # Named by a second name; the first one is still there.
            exporter._rename_new = lambda *a: False
            link, discard, named = exporter._link, exporter._discard, []
            # Only the tidying after the video got the name it was to have. The same two steps happen once before,
            # when the checked file is renamed from ".exporting-" to ".finished-".
            exporter._link = lambda a, b: (link(a, b), ".finished-" in Path(b).name or named.append(1))[0]
            exporter._discard = lambda *a: os._exit(7) if named else discard(*a)
        import json
        info, index = probe(Path({str(video)!r}))
        exporter.export(info, index, None, Path({str(target)!r}), ExportSettings(), lambda *a: None, replace=False,
                        began=lambda p: said.write_text(json.dumps({{"partial": str(p)}}), "utf-8"),
                        finished=lambda p, r: said.write_text(
                            json.dumps({{"validated": {{"file": str(p), **r}}}}), "utf-8"))
    """)
    return subprocess.run([sys.executable, "-c", code], timeout=120).returncode


def crashed_export(start, project, target: Path, said: dict):  # noqa: F811
    """The queue of a window that ended while its export was at that point."""
    q = start()
    task = q.add(ask(project, "export", [(0, N)], target=str(target), replace=False), project)
    assert task.state == RUNNING
    for message in said:
        q.engine.jobs[-1]["event"](message)
    end_without_a_word(q)
    return task


@pytest.fixture
def start(tmp_path, desk):
    desk()

    def go():
        return Queue(Bench(), tmp_path / "window", Keep(tmp_path / "queue"))

    return go


def test_c17_c19_ended_after_checking_and_before_naming(video, start, project, tmp_path):  # noqa: F811
    out = tmp_path / "out"
    out.mkdir()
    target = out / "film.mp4"
    assert export_that_dies(video, target, "before naming") == 7
    said = json.loads(Path(str(target) + ".said").read_text("utf-8"))
    Path(str(target) + ".said").unlink()
    kept = Path(said["validated"]["file"])
    assert os.listdir(out) == [kept.name] and ".finished-" in kept.name and frames(kept) == N
    task = crashed_export(start, project, target, [{"partial": str(kept).replace(".finished-", ".exporting-")}, said])
    r = start()
    back = r.find(task.id)
    assert back.state == FAILED and "CleanFrame ended before it was saved as “film.mp4”" in back.error
    assert kept.name in back.hint and frames(kept) == N, "it was not taken for an unfinished file and removed"
    assert back.finished["file"] == str(kept) and back.details["publication"]
    r.retry(back.id)
    assert r.engine.jobs[-1]["op"] == "publish" and r.engine.jobs[-1]["finished"]["expect"] == exporter.sample(kept)
    assert r.engine.jobs[-1]["target"] == str(target) and r.engine.jobs[-1]["replace"] is False
    r.remove(back.id) if back is not r.running() else None
    r.close()
    assert frames(kept) == N, "taking the job off the list or closing does not remove the video either"


def test_c19_an_unfinished_file_is_still_removed(video, start, project, tmp_path):  # noqa: F811
    target = tmp_path / "film.mp4"
    half = tmp_path / "film.exporting-abcd1234.mp4"
    half.write_bytes(b"half a video")
    theirs = tmp_path / "film.finished-zzzz.mp4"
    theirs.write_bytes(THEIRS)  # Not named by any job: nothing of CleanFrame's concern.
    task = crashed_export(start, project, target, [{"partial": str(half)}])
    r = start()
    assert r.find(task.id).state == INTERRUPTED and not half.exists() and theirs.read_bytes() == THEIRS
    assert r.find(task.id).finished == {}


@pytest.mark.parametrize("where", ["after naming", "before tidying"])
def test_c18_ended_after_naming(video, start, project, tmp_path, where):  # noqa: F811
    if where == "before tidying" and WINDOWS:
        pytest.skip("Windows moves the file in one step; there is no second name to tidy away")
    out = tmp_path / "out"
    out.mkdir()
    target = out / "film.mp4"
    (out / "film (2).mp4").write_bytes(THEIRS)
    assert export_that_dies(video, target, where) == 7
    said = json.loads(Path(str(target) + ".said").read_text("utf-8"))
    Path(str(target) + ".said").unlink()
    kept = Path(said["validated"]["file"])
    assert frames(target) == N and kept.exists() == (where == "before tidying")
    task = crashed_export(start, project, target, [said])
    r = start()
    back = r.find(task.id)
    assert back.state == DONE and back.reply["path"] == str(target) and back.reply["frames"] == N, back.error
    assert any("ended right after this video was saved" in note for note in back.reply["notes"])
    assert sorted(os.listdir(out)) == ["film (2).mp4", "film.mp4"], "the left-over second name is gone"
    assert frames(target) == N and (out / "film (2).mp4").read_bytes() == THEIRS
    assert not r.restored(), "nothing is exported a second time"


def test_c18_a_file_of_the_same_name_that_is_not_the_video(video, start, project, tmp_path):  # noqa: F811
    """The finished file is gone and something has the name: only if it is the video is the job called done."""
    out = tmp_path / "out"
    out.mkdir()
    target = out / "film.mp4"
    assert export_that_dies(video, target, "after naming") == 7
    said = json.loads(Path(str(target) + ".said").read_text("utf-8"))
    Path(str(target) + ".said").unlink()
    target.write_bytes(THEIRS)
    task = crashed_export(start, project, target, [said])
    r = start()
    assert r.find(task.id).state == INTERRUPTED and target.read_bytes() == THEIRS
    assert r.find(task.id).finished == {}


def test_the_list_says_what_the_file_is_at_once(start, project, tmp_path):  # noqa: F811
    """Between checking and naming there is a moment. The queue writes down what the file is before that moment is
    over, not a quarter of a second later."""
    kept = tmp_path / "film.finished-abcd1234.mp4"
    kept.write_bytes(b"the video")
    q = start()
    task = q.add(ask(project, "export", [(0, N)], target=str(tmp_path / "film.mp4")), project)
    q.engine.jobs[-1]["event"]({"validated": {"file": str(kept), "frames": N, "expect": {"size": 9, "sample": "x"}}})
    on_disk = json.loads(q.keep.file.read_text("utf-8"))["tasks"][0]
    assert on_disk["finished"] == {"file": str(kept), "expect": {"size": 9, "sample": "x"}, "result": {"frames": N}}
    assert on_disk["partial"] == str(kept) and task.finished["file"] == str(kept)
    q.engine.end()
    assert task.state == DONE and task.finished == {}


# -- in the window
def test_the_window_offers_to_save_the_finished_video(desk, clip, tmp_path, monkeypatch):
    from cleanframe.quick import dialogs

    d = desk(clip)
    d.key("R")
    d.drag([d.at(100, 180), d.at(320, 220)])
    work, q = d.s.work, d.s.work.queue
    q.engine = work.engine = Bench()
    q.held = "Not now."
    work.export(str(tmp_path / "film.mp4"), ExportSettings(), True)
    QCoreApplication.processEvents()
    task = q.tasks[0]
    kept = tmp_path / "film.finished-abcd1234.mp4"
    kept.write_bytes(b"the finished video")
    # As the queue is left when naming the finished video failed.
    task.state, task.hold, task.error = RUNNING, "", ""
    q._failed(task, "The video is finished, but it could not be saved as “film.mp4”: Permission denied.", "", {
        "kept": str(kept), "target": task.target, "publication": True, "reason": "Permission denied", "left": "",
        "expect": exporter.sample(kept), "result": {"frames": 3}})
    QCoreApplication.processEvents()
    row = work.tasks[0]
    assert row["state"] == FAILED and row["kept"] and row["again"]
    d.settle()
    if not d.there("queue list"):
        d.s.commands.run("queue")
        d.settle()
    assert d.find("job elsewhere 0").property("visible") and d.find("job again 0").property("text") == "Save it now"
    q.held = ""
    (tmp_path / "usb").mkdir()
    monkeypatch.setattr(dialogs.Dialogs, "pick", lambda _s, *_a, **_k: str(tmp_path / "usb" / "wanted.mp4"))
    work.act("redirect", task.id)
    QCoreApplication.processEvents()
    assert [job["op"] for job in q.engine.jobs] == ["publish"], "only saving is asked of the engine"
    message = q.engine.jobs[0]
    assert message["target"] == str(tmp_path / "usb" / "wanted.mp4") and message["replace"] is False
    assert message["finished"]["file"] == str(kept) and message["finished"]["expect"] == exporter.sample(kept)
    assert kept.read_bytes() == b"the finished video"
    q.cancel()
    q.remove(task.id)
    d.s.mayClose()
    assert kept.read_bytes() == b"the finished video", "taking the job away never takes the video away"
