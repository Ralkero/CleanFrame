"""CF-07: a finished export gets its name without ever writing over a file that has it, whoever made that file and
whenever, unless replacing was agreed to. And a finished video is not thrown away because naming it failed."""

import multiprocessing
import os
import sys
from pathlib import Path

import pytest

import cleanframe.pipeline.export as exporter
from cleanframe.errors import CleanFrameError
from cleanframe.evaluation import synth
from cleanframe.media import probe
from cleanframe.pipeline.export import _publish, export
from cleanframe.project import ExportSettings

from .publish_actors import WAYS, limit, publisher

WINDOWS = os.name == "nt"
N = 12


@pytest.fixture(params=WAYS)
def way(request, monkeypatch, tmp_path):
    """Each way a name can be taken on this system, one at a time."""
    if request.param == "renameat2":
        a, b = tmp_path / "probe-a", tmp_path / "probe-b"
        a.write_text("x")
        if not exporter._rename_new(a, b):
            pytest.skip("renameat2 with RENAME_NOREPLACE is not available here (kernel, C library or file system); "
                        "the link and reserve ways are tried")
        b.unlink()
    limit(request.param, monkeypatch.setattr)
    return request.param


def part(folder: Path, text: str = "new") -> Path:
    file = folder / f"video.exporting-{text}.mp4"
    file.write_text(text)
    return file


def everything(folder: Path) -> dict:
    return {p.name: p.read_bytes() if p.is_file() else None for p in folder.iterdir()}


# -- taking the name
def test_a_free_name_is_taken(tmp_path, way):
    new = part(tmp_path)
    assert _publish(new, tmp_path / "a.mp4", False) == tmp_path / "a.mp4"
    assert everything(tmp_path) == {"a.mp4": b"new"}


def test_a_file_with_the_name_is_kept(tmp_path, way):
    target = tmp_path / "a.mp4"
    target.write_text("mine")
    assert _publish(part(tmp_path), target, False) == tmp_path / "a (2).mp4"
    assert everything(tmp_path) == {"a.mp4": b"mine", "a (2).mp4": b"new"}


def test_a_file_with_the_name_is_replaced_when_that_was_agreed(tmp_path, way):
    target = tmp_path / "a.mp4"
    target.write_text("mine")
    assert _publish(part(tmp_path), target, True) == target
    assert everything(tmp_path) == {"a.mp4": b"new"}


def test_the_next_free_number(tmp_path, way):
    for name in ("a.mp4", "a (2).mp4", "a (3).mp4", "a (5).mp4"):
        (tmp_path / name).write_text(name)
    assert _publish(part(tmp_path), tmp_path / "a.mp4", False).name == "a (4).mp4"
    assert _publish(part(tmp_path, "second"), tmp_path / "a.mp4", False).name == "a (6).mp4"
    assert everything(tmp_path) == {"a.mp4": b"a.mp4", "a (2).mp4": b"a (2).mp4", "a (3).mp4": b"a (3).mp4",
                                    "a (4).mp4": b"new", "a (5).mp4": b"a (5).mp4", "a (6).mp4": b"second"}


def test_a_folder_with_the_name_is_not_a_free_name(tmp_path, way):
    (tmp_path / "a.mp4").mkdir()
    (tmp_path / "a.mp4" / "inside.txt").write_text("inside")
    assert _publish(part(tmp_path), tmp_path / "a.mp4", False).name == "a (2).mp4"
    assert (tmp_path / "a.mp4" / "inside.txt").read_text() == "inside"


@pytest.mark.skipif(WINDOWS, reason="needs the right to make symbolic links, which this is not about on Windows")
def test_a_link_that_leads_nowhere_is_not_a_free_name(tmp_path, way):
    """``exists()`` says no to such a name, and a plain rename would replace the link."""
    os.symlink(tmp_path / "nothing", tmp_path / "a.mp4")
    assert _publish(part(tmp_path), tmp_path / "a.mp4", False).name == "a (2).mp4"
    assert os.readlink(tmp_path / "a.mp4") == str(tmp_path / "nothing") and not (tmp_path / "nothing").exists()


def appears(monkeypatch, owner, name: str, at: int = 1):
    """Right before this step is taken for the first time, somebody else puts a file where the video is to go."""
    real, done = getattr(owner, name), []

    def step(*args, **kwargs):
        there = Path(os.fsdecode(args[at] if name != "open" else args[0]))
        wanted = name != "open" or (args[1] & os.O_EXCL)
        if wanted and not done and not os.path.lexists(there) and ".exporting-" not in there.name:
            there.write_text("theirs")
            done.append(there)
        return real(*args, **kwargs)

    monkeypatch.setattr(owner, name, step)
    return done


def test_a_file_that_appears_at_the_last_moment_is_kept(tmp_path, way, monkeypatch):
    """Between any looking and the step that takes the name, another program makes a file with it."""
    also = []
    if way == "rename":
        done = appears(monkeypatch, os, "rename")
    elif way == "renameat2":
        done = appears(monkeypatch, exporter, "_rename_new")
    elif way == "link":
        done = appears(monkeypatch, exporter, "_link")
    else:
        done = appears(monkeypatch, os, "open")
        also = appears(monkeypatch, os, "rename")  # Where the audited version took the name.
    placed = _publish(part(tmp_path), tmp_path / "a.mp4", False)
    assert done or also, "the file did appear"
    assert placed.name == "a (2).mp4"
    assert everything(tmp_path) == {"a.mp4": b"theirs", "a (2).mp4": b"new"}


@pytest.mark.skipif(WINDOWS, reason="Windows takes a name in one step and has no reserving")
def test_a_reserved_name_that_was_swapped_is_left_alone(tmp_path, monkeypatch):
    """Without links the name is held by an empty file first. If that is no longer ours when the video is moved
    there, it belongs to somebody else."""
    limit("reserve", monkeypatch.setattr)
    real, done = os.lstat, []

    def swap(path) -> None:
        if not done and os.path.exists(path):
            done.append(1)
            os.unlink(path)
            Path(path).write_text("theirs")

    def lstat(path, *a, **k):
        # Only once the empty file is there: others ask about the name before, to see where it leads.
        if Path(os.fsdecode(path)).name == "a.mp4":
            swap(path)
        return real(path, *a, **k)

    # Since 1.4D.1 the name is not held by an empty file that is looked at again: the video is copied into the file
    # that was made under the name, through its handle. The same swap, at the moment that exists there: after the
    # bytes are written and before the name is looked at for the last time.
    synced = os.fsync
    monkeypatch.setattr(os, "fsync", lambda handle: (swap(tmp_path / "a.mp4"), synced(handle))[1])
    monkeypatch.setattr(os, "lstat", lstat)
    assert _publish(part(tmp_path), tmp_path / "a.mp4", False).name == "a (2).mp4" and done
    assert everything(tmp_path) == {"a.mp4": b"theirs", "a (2).mp4": b"new"}


@pytest.mark.skipif(WINDOWS, reason="Windows takes a name in one step and has no reserving")
def test_a_reserved_name_is_given_back_when_moving_fails(tmp_path, monkeypatch):
    """Up to 0.4.0-preview.3 the name was held by an empty file, the video was renamed onto it, and the empty file
    was removed by its name if that failed. Since 1.4D.1 (CF-10) nothing is renamed onto a name and nothing is
    removed by a name, because either could hit a file that another program put there in between. The video is
    copied into the file that was made; if that fails, the file is emptied through its handle and the name is left.
    So this test no longer asks that nothing stays behind. It asks what can still be promised: the failure is told,
    the finished video is whole where it was, and what has the name holds nothing of it."""
    limit("reserve", monkeypatch.setattr)
    (tmp_path / "other.txt").write_text("other")
    new = part(tmp_path)

    def refuse(*a, **k):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(os, "rename", refuse)  # Where the version before moved the video.
    monkeypatch.setattr(os, "fsync", refuse)  # Where this one finishes its copy.
    with pytest.raises(OSError) as caught:
        _publish(new, tmp_path / "a.mp4", False)
    assert caught.value.errno == 13
    left = everything(tmp_path)
    assert left.pop("a.mp4", b"") == b"", "an empty file may have the name; a part of the video never"
    assert left == {"other.txt": b"other", new.name: b"new"}


@pytest.mark.skipif(WINDOWS, reason="Windows has one way, see the next test")
def test_without_links_the_name_is_still_taken_safely(tmp_path, monkeypatch):
    """FAT, some network storage: making a second name for a file is refused in different words."""
    import errno

    monkeypatch.setattr(exporter, "_rename_new", lambda *_a: False)
    for n, number in enumerate((errno.EPERM, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EMLINK, errno.ENOSYS)):
        folder = tmp_path / str(n)
        folder.mkdir()

        def refuse(*_a, number=number):
            raise OSError(number, os.strerror(number))

        monkeypatch.setattr(exporter, "_link", refuse)
        (folder / "a.mp4").write_text("mine")
        assert _publish(part(folder), folder / "a.mp4", False).name == "a (2).mp4"
        assert _publish(part(folder, "third"), folder / "a.mp4", False).name == "a (3).mp4"
        assert everything(folder) == {"a.mp4": b"mine", "a (2).mp4": b"new", "a (3).mp4": b"third"}


@pytest.mark.skipif(not WINDOWS, reason="about Windows")
def test_what_windows_is_relied_on_for(tmp_path):
    """Renaming onto a name that exists fails there, whatever has the name. If that ever changes, this says so."""
    new = part(tmp_path)
    (tmp_path / "file.mp4").write_text("mine")
    (tmp_path / "folder.mp4").mkdir()
    for taken in ("file.mp4", "folder.mp4"):
        with pytest.raises(FileExistsError):
            os.rename(new, tmp_path / taken)
    assert new.read_text() == "new" and (tmp_path / "file.mp4").read_text() == "mine"
    assert os.listdir(tmp_path / "folder.mp4") == []


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="renameat2 is a call of Linux")
def test_what_linux_offers(tmp_path):
    """On the usual file systems Linux can rename without replacing, in one step."""
    new = part(tmp_path)
    (tmp_path / "taken.mp4").write_text("mine")
    with pytest.raises(FileExistsError):
        exporter._rename_new(new, tmp_path / "taken.mp4")
    assert new.read_text() == "new" and (tmp_path / "taken.mp4").read_text() == "mine"
    if not exporter._rename_new(new, tmp_path / "free.mp4"):
        pytest.skip("this file system has no renameat2; nothing was renamed, which is what False promises")
    assert not new.exists() and (tmp_path / "free.mp4").read_text() == "new"


# -- several at once
@pytest.mark.parametrize("taken", [False, True])
def test_many_processes_publish_under_one_name(tmp_path, way, taken):
    """Real processes that all take the name at the same moment. Each video is there afterwards, whole, under a name
    of its own, and a file that had the name keeps it."""
    ctx = multiprocessing.get_context("spawn")
    many = 8
    for attempt in range(3):
        folder = tmp_path / f"{attempt}"
        folder.mkdir()
        target = folder / "a.mp4"
        if taken:
            target.write_text("mine")
        said, gate = ctx.Queue(), ctx.Event()
        actors = [ctx.Process(target=publisher, args=(str(folder), f"video{n}", str(target), said, gate, way))
                  for n in range(many)]
        for a in actors:
            a.start()
        gate.set()
        answers = [said.get(timeout=90) for _ in actors]
        for a in actors:
            a.join(30)
        assert [error for _, _, error in answers if error] == []
        placed = {name: Path(out) for name, out, _ in answers}
        assert len(set(placed.values())) == many, "every video has a name of its own"
        first = 2 if taken else 1
        names = {"a.mp4" if n == 1 else f"a ({n}).mp4" for n in range(first, first + many)}
        assert {p.name for p in placed.values()} == names
        for name, out in placed.items():
            assert out.read_bytes() == name.encode() * 500, "and is whole"
        assert set(os.listdir(folder)) == names | ({"a.mp4"} if taken else set()), "nothing is left over"
        if taken:
            assert target.read_text() == "mine"


# -- a whole export
@pytest.fixture(scope="module")
def video(tmp_path_factory):
    return synth.write_video(tmp_path_factory.mktemp("publish") / "in.mp4", synth.moving_camera(N, 64, 96, seed=3),
                             fps=12)


def run(video, target, **more):
    info, index = probe(video)
    return export(info, index, None, target, ExportSettings(), lambda *_a: None, **more)


def frames(path) -> int:
    return len(probe(path)[1])


def test_an_export_does_not_replace_unless_told_to(video, tmp_path, way):
    target = tmp_path / "out.mp4"
    target.write_text("mine")
    result = run(video, target, replace=False)
    assert Path(result.path) == tmp_path / "out (2).mp4" and target.read_text() == "mine"
    assert any("out (2).mp4" in note for note in result.notes)
    assert frames(result.path) == N and sorted(os.listdir(tmp_path)) == ["out (2).mp4", "out.mp4"]
    replaced = run(video, target, replace=True)
    assert Path(replaced.path) == target and frames(target) == N
    assert sorted(os.listdir(tmp_path)) == ["out (2).mp4", "out.mp4"]


def test_a_finished_video_is_kept_when_it_cannot_be_named(video, tmp_path, monkeypatch):
    """The folder refuses the new name. The video is whole, so it stays, and the message says where."""
    (tmp_path / "other.txt").write_text("other")

    def refuse(partial, out):
        raise PermissionError(13, "Permission denied", str(out))

    monkeypatch.setattr(exporter, "_place", refuse)
    with pytest.raises(CleanFrameError) as caught:
        run(video, tmp_path / "out.mp4", replace=False)
    kept = Path(caught.value.details["kept"])
    assert kept.parent == tmp_path and kept.is_file() and frames(kept) == N, "the whole video"
    assert kept.name in caught.value.hint and "out.mp4" in str(caught.value)
    assert "Permission denied" in str(caught.value)
    assert sorted(os.listdir(tmp_path)) == sorted([kept.name, "other.txt"])
    assert (tmp_path / "other.txt").read_text() == "other"
    monkeypatch.undo()
    assert run(video, tmp_path / "out.mp4", replace=False).path == str(tmp_path / "out.mp4"), "and it works again"
    assert kept.is_file(), "what was kept is the person's now, and is not cleaned away"


def test_a_failed_replacement_leaves_the_old_file(video, tmp_path, monkeypatch):
    target = tmp_path / "out.mp4"
    target.write_text("mine")

    def refuse(a, b, **k):
        raise PermissionError(13, "Permission denied", str(b))

    monkeypatch.setattr(os, "replace", refuse)
    with pytest.raises(CleanFrameError) as caught:
        run(video, target, replace=True)
    assert target.read_text() == "mine" and frames(caught.value.details["kept"]) == N


def test_cleaning_up_can_fail_without_harm(video, tmp_path, monkeypatch, way):
    """The video has its name. That the unfinished file cannot be removed afterwards does not make the export wrong,
    and never takes the video with it."""
    real = Path.unlink

    def unlink(self, missing_ok=False):
        if ".exporting-" in self.name:
            raise PermissionError(13, "Permission denied", str(self))
        return real(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", unlink)
    result = run(video, tmp_path / "out.mp4", replace=False)
    assert Path(result.path) == tmp_path / "out.mp4" and frames(result.path) == N
    left = [p for p in tmp_path.iterdir() if p.name != "out.mp4"]
    if way in ("rename", "renameat2"):
        assert left == [], "the file itself was moved, so nothing is left"
    else:
        # A second name for the same video, which could not be taken away. Where the video had to be copied to get
        # its name (0.4.0-preview.4), it is the file it was copied from: a second, complete video.
        assert len(left) <= 1 and all(
            os.path.samefile(p, result.path) or (way == "reserve" and p.read_bytes() == Path(result.path).read_bytes())
            for p in left)
        monkeypatch.undo()
        for p in left:
            p.unlink()
        assert frames(result.path) == N, "removing the left-over name does nothing to the video"


def test_an_export_that_is_cut_off_while_naming(video, tmp_path, monkeypatch, way):
    """Stopped at the very moment the name is taken: under the name there is the whole video or nothing, and what was
    there before is untouched."""
    (tmp_path / "other.mp4").write_text("other")
    # Since 0.4.0-preview.4 the checked file is first renamed to say that it is finished, so the step that counts
    # is the one whose new name is the target. Where no step of the system takes a name only if it is free, the
    # name is taken by making a new file, and the video is copied into it.
    hook = {"rename": (os, "rename"), "renameat2": (exporter, "_rename_new"), "link": (exporter, "_link"),
            "reserve": (os, "open") if hasattr(exporter, "_copy_new") else (os, "rename")}[way]
    real = getattr(*hook)
    for when in ("before", "after"):
        target = tmp_path / f"{when}.mp4"

        def step(*args, when=when, target=target, **kwargs):
            name = Path(os.fsdecode(args[0 if hook[1] == "open" else 1])).name
            old = not hasattr(exporter, "_copy_new") and ".exporting-" in os.fsdecode(args[0])
            if name != target.name and not old:
                return real(*args, **kwargs)
            if when == "after":
                made = real(*args, **kwargs)
                if hook[1] == "open":
                    os.close(made)
            raise KeyboardInterrupt

        monkeypatch.setattr(*hook, step)
        with pytest.raises(KeyboardInterrupt):
            run(video, target, replace=False)
        monkeypatch.setattr(*hook, real)
        if when == "before":
            assert not os.path.lexists(target), "not even the empty file that held the name"
        elif hook[1] == "open":
            # The name was taken and nothing copied yet. The empty file is left: removing "the file with this name"
            # could remove somebody else's. The video itself is whole, under the name that says it is finished.
            assert target.stat().st_size == 0
            assert [frames(p) for p in tmp_path.iterdir() if ".exporting-" in p.name or ".finished-" in p.name
                    ] == [N, N], "the finished video of this attempt and of the one before, both kept"
        else:
            assert frames(target) == N
        assert (tmp_path / "other.mp4").read_text() == "other"
    for leftover in tmp_path.iterdir():  # Whatever is still there is whole or is no video at all.
        if leftover.suffix == ".mp4" and leftover.stat().st_size and leftover.name != "other.mp4":
            assert frames(leftover) == N
