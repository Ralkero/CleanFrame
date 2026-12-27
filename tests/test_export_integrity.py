"""CF-02: an export has every frame it should have, or it is not saved. Leaving frames out is a choice, and is told."""

from fractions import Fraction

import av
import numpy as np
import pytest

from cleanframe.errors import Cancelled, MediaError
from cleanframe.evaluation import synth
from cleanframe.media import FrameReader, probe
from cleanframe.media import cut as cutting
from cleanframe.pipeline import export as exporter
from cleanframe.pipeline import integrity
from cleanframe.pipeline.export import export
from cleanframe.pipeline.integrity import IntegrityError
from cleanframe.project import ExportSettings

N = 100
WHOLE, PART = None, (20, 90)


def quiet(stage, fraction):
    pass


def numbered(n=N, seed=4):
    """Every frame is unlike its neighbours: a bright bar moves across a moving picture."""
    frames = synth.moving_camera(n, 120, 160, seed=seed)
    for k in range(n):
        frames[k, 8:24, (k * 7) % 140 : (k * 7) % 140 + 16] = 255
    return frames


@pytest.fixture(scope="module")
def healthy(tmp_path_factory):
    return synth.write_video(tmp_path_factory.mktemp("healthy") / "healthy.mp4", numbered(), fps=24)


def damage(path, target, places, keep=8):
    """Overwrite the data of these frames in the file, all but its first bytes. The list of frames stays whole."""
    with av.open(str(path)) as c:
        packets = sorted((p.pts, p.pos, p.size) for p in c.demux(c.streams.video[0]) if p.size)
    data = bytearray(path.read_bytes())
    for k in places:
        _, pos, size = packets[k]
        data[pos + keep : pos + size] = bytes(size - keep)
    target.write_bytes(data)
    return target


def really_there(path):
    """Which frames a plain decoder gives, asked without CleanFrame's reader. None if it gives up."""
    info, index = probe(path)
    got = []
    with av.open(str(path)) as c:
        try:
            for packet in c.demux(c.streams.video[0]):
                try:
                    got += [index.lookup(f.pts) for f in packet.decode() if f.pts is not None]
                except av.error.InvalidDataError:
                    pass
        except av.FFmpegError:
            return None
    return sorted(i for i in got if i is not None)


@pytest.fixture(scope="module")
def hevc(tmp_path_factory):
    """Real damage that a decoder passes over without a word: one frame, and a whole group of them."""
    folder = tmp_path_factory.mktemp("hevc")
    good = synth.write_video(folder / "good.mp4", numbered(60, 6), fps=24, codec="libx265",
                             options={"crf": "22", "x265-params": "keyint=10:log-level=none"})
    return {"good": good, "between": damage(good, folder / "between.mp4", [23]),
            "key": damage(good, folder / "key.mp4", [20])}


def lose(monkeypatch, index, lost=(), twice=(), late=()):
    """Make the decoder lose, repeat or delay frames, in both ways of reading a video."""
    held = []  # Kept between the pieces of the file, which often hold one picture each.

    def change(pairs):
        for i, frame in pairs:
            if i in lost:
                continue
            if i in late:
                held.append((i, frame))
                continue
            yield i, frame
            if i in twice:
                yield i, frame
            while held:
                yield held.pop()

    real = exporter._decoded
    monkeypatch.setattr(exporter, "_decoded", lambda packet: [f for _, f in change(
        (index.lookup(f.pts), f) for f in real(packet))])
    frames = FrameReader.frames
    monkeypatch.setattr(FrameReader, "frames", lambda self, a=0, b=None: change(frames(self, a, b))
                        if self.index is index else frames(self, a, b))
    return held


def run(source, target, span=WHOLE, **more):
    info, index = probe(source)
    settings = ExportSettings(quality="very_high", **more.pop("settings", {}))
    return export(info, index, None, target, settings, more.pop("report", quiet), span, **more)


def leftovers(folder):
    return sorted(p.name for p in folder.iterdir() if ".exporting-" in p.name)


def times(path):
    """When each picture and the first sound are, in seconds, as the file itself says."""
    with av.open(str(path)) as c:
        video = sorted(float(p.pts * p.time_base) for p in c.demux(c.streams.video[0]) if p.size and p.pts is not None)
    with av.open(str(path)) as c:
        sound = [float(p.pts * p.time_base) for p in c.demux(c.streams.audio[0]) if p.size and p.pts is not None]
    return np.array(video), (min(sound) if sound else None), len(sound)


@pytest.mark.parametrize("span", [WHOLE, PART], ids=["whole", "part"])
def test_a_healthy_video_passes_every_check(healthy, tmp_path, span):
    done = run(healthy, tmp_path / "out.mp4", span)
    report = done.integrity
    n = N if span is None else span[1] - span[0]
    assert report["mode"] == "strict" and report["state"] == integrity.PASSED
    assert (report["expected"], report["written"], report["missing"], report["missing_count"]) == (n, n, [], 0)
    assert report["checks"] == {"frames": "passed", "order": "passed", "timing": "passed", "pictures": "passed",
                                "size": "passed", "sound": "passed", "subtitles": "not applicable",
                                "chapters": "not applicable",
                                # Since 0.4.0-preview.4 (CF-12), each a statement of its own:
                                "source": "passed", "decoding": "passed", "publication": "passed"}
    assert report["pictures_compared"] == 8 and report["timing_ms"] < 1.1
    assert report["sound_compared"] == ("with the source" if span else "by counting its pieces")
    assert len(probe(done.path)[1]) == n and not done.notes


@pytest.mark.parametrize("span", [WHOLE, PART], ids=["whole", "part"])
@pytest.mark.parametrize(("lost", "words"), [
    ([50], "frame 51 could not be read"), ([20] if True else [], "frame 21"), ([0, 20], "frame"),
    ([89, 99], "frame"), ([40, 41, 42, 43, 44], "frames 41 to 45")], ids=["one", "at 20", "first", "last", "five"])
def test_strict_refuses_a_video_with_lost_frames(healthy, tmp_path, monkeypatch, span, lost, words):
    info, index = probe(healthy)
    a, b = span or (0, N)
    lost = [i for i in lost if a <= i < b]
    lose(monkeypatch, index, lost=lost)
    target = tmp_path / "out.mp4"
    with pytest.raises(IntegrityError, match=words) as failure:
        export(info, index, None, target, ExportSettings(), quiet, span)
    details = failure.value.details
    assert details["recoverable"] and details["mode"] == "strict"
    assert [a, b] not in details["kept"] and details["written"] < b - a
    assert not target.exists() and not leftovers(tmp_path), "nothing was saved"
    assert "kept" in failure.value.hint and "leave out" in failure.value.hint


def test_99_of_100_frames_is_not_a_finished_export(healthy, tmp_path, monkeypatch):
    """The case of the audit: one frame short, and both counts that used to be compared agree with each other."""
    info, index = probe(healthy)
    lose(monkeypatch, index, lost=[50])
    with pytest.raises(IntegrityError) as failure:
        export(info, index, None, tmp_path / "out.mp4", ExportSettings(), quiet)
    assert "frame 51 could not be read" in str(failure.value) and failure.value.details["missing"] == [[50, 51]]
    assert failure.value.details["read_to"] == 50, "it ended there, and says so"
    assert not (tmp_path / "out.mp4").exists()


@pytest.mark.parametrize("span", [WHOLE, PART], ids=["whole", "part"])
@pytest.mark.parametrize("lost", [[50], [0, 1, 20, 21], [98, 99, 88, 89], [40, 41, 42, 43, 44], [3, 30, 31, 77]],
                         ids=["middle", "beginning", "end", "five in a row", "several places"])
def test_recovery_leaves_out_what_is_lost_and_says_exactly_what(healthy, tmp_path, monkeypatch, span, lost):
    info, index = probe(healthy)
    a, b = span or (0, N)
    lost = sorted(i for i in lost if a <= i < b)
    kept = [i for i in range(a, b) if i not in lost]
    lose(monkeypatch, index, lost=lost)
    done = export(info, index, None, tmp_path / "out.mp4", ExportSettings(quality="very_high"), quiet, span,
                  recover=True)
    report = done.integrity
    assert report["mode"] == "recover" and report["state"] == integrity.WARNINGS
    assert report["missing"] == integrity.spans(lost) and report["missing_count"] == len(lost)
    assert report["kept"] == integrity.spans(kept) and report["written"] == len(kept) == done.frames
    assert report["checks"]["frames"] == report["checks"]["timing"] == report["checks"]["pictures"] == "passed"
    assert any(f"{len(lost)} frame" in note and "not in the file" in note for note in done.notes)
    monkeypatch.undo()

    # The file, looked at without what the export said about itself.
    made, new = probe(done.path)
    assert len(new) == len(kept)
    old = (index.pts[kept] - index.pts[a]) * float(index.time_base)
    video, sound, _ = times(done.path)
    assert np.abs((video - video[0]) - (old - old[0])).max() < 0.0011, "every picture is as far from the others"
    before, first, _ = times(healthy)  # How far pictures and sound are apart in the source: the sound's lead-in.
    lead = before[0] - first if span is None else 0.0
    assert video[0] - sound == pytest.approx(old[0] + lead, abs=0.0011 if span is None else 0.03)
    assert report["shift_ms"] == pytest.approx(old[0] * 1000, abs=1.1)
    with FrameReader(info, index) as source, FrameReader(made, new) as result:
        for place in (0, len(kept) // 2, len(kept) - 1):
            picture = result.frame(place, exact=True).to_ndarray(format="gray").astype(float)
            off = {i: np.abs(source.frame(i).to_ndarray(format="gray").astype(float) - picture).mean()
                   for i in range(max(0, kept[place] - 2), min(N, kept[place] + 3))}
            assert min(off, key=off.get) == kept[place], (place, off)


@pytest.mark.parametrize("span", [WHOLE, PART], ids=["whole", "part"])
def test_sound_stays_in_step_when_frames_are_missing(healthy, tmp_path, monkeypatch, span):
    info, index = probe(healthy)
    a, b = span or (0, N)
    lose(monkeypatch, index, lost=[a, a + 1, a + 2, 60, 61])
    done = export(info, index, None, tmp_path / "out.mp4", ExportSettings(), quiet, span, recover=True)
    monkeypatch.undo()
    made, new = probe(done.path)
    video, sound, pieces = times(done.path)
    before, first, all_pieces = times(healthy)
    if span is None:
        assert video[0] - sound == pytest.approx(3 / 24 + before[0] - first, abs=0.0011)
        assert pieces == all_pieces, "the sound was copied whole"
    else:
        assert video[0] - sound == pytest.approx(3 / 24, abs=0.03), "the pictures begin three frames after the sound"
    off = cutting.apart((info, index, info.audio[0].index), (made, new, made.audio[0].index),
                        index.time(a + 3), 2.0)
    assert not off or max(map(abs, off)) < 0.012
    assert any("begin 125 ms after the sound" in note for note in done.notes)


@pytest.mark.parametrize("span", [WHOLE, PART], ids=["whole", "part"])
@pytest.mark.parametrize(("fault", "words", "key"), [("twice", "came a second time", "repeated"),
                                                      ("late", "could not be read", "late")])
def test_repeated_and_swapped_frames(healthy, tmp_path, monkeypatch, span, fault, words, key):
    info, index = probe(healthy)
    held = lose(monkeypatch, index, **{fault: [45]})
    # A frame that is late is first of all not there when it should be.
    with pytest.raises(IntegrityError, match=f"frame 46 {words}") as failure:
        export(info, index, None, tmp_path / "strict.mp4", ExportSettings(), quiet, span)
    assert failure.value.details["repeated" if fault == "twice" else "missing"] == [[45, 46]]
    assert failure.value.details["recoverable"] and not (tmp_path / "strict.mp4").exists()
    held.clear()

    done = export(info, index, None, tmp_path / "out.mp4", ExportSettings(), quiet, span, recover=True)
    report, (a, b) = done.integrity, span or (0, N)
    assert report[key] == [[45, 46]] and report["state"] == integrity.WARNINGS
    # One that comes twice is written once, and nothing is missing. One that comes too late is missing.
    assert report["missing"] == ([] if fault == "twice" else [[45, 46]])
    assert len(probe(done.path)[1]) == b - a - (fault == "late")
    video, _, _ = times(done.path)
    assert (np.diff(video) > 0).all()


def test_a_frame_at_the_wrong_time_is_found_although_none_is_missing(healthy, tmp_path, monkeypatch):
    info, index = probe(healthy)
    ready = exporter._Pictures.ready
    step = int(index.pts[1] - index.pts[0])

    def late(self, frame, i, index):
        done = ready(self, frame, i, index)
        if i >= 60:
            done.pts += 3 * step
        return done

    monkeypatch.setattr(exporter._Pictures, "ready", late)
    target = tmp_path / "out.mp4"
    target.write_bytes(b"what was there before")
    with pytest.raises(IntegrityError, match="did not pass its final check") as failure:
        export(info, index, None, target, ExportSettings(), quiet, replace=True)
    report = failure.value.details
    assert "Frame 61 moved by 125.0 ms" in failure.value.hint
    assert report["checks"]["frames"] == "passed" and report["checks"]["timing"] == "failed"
    assert report["checks"]["pictures"] == "not performed", "what was not looked at is not called passed"
    assert report["state"] == "failed" and "recoverable" not in report
    assert target.read_bytes() == b"what was there before" and not leftovers(tmp_path)


def test_a_wrong_picture_is_found(healthy, tmp_path, monkeypatch):
    info, index = probe(healthy)
    ready = exporter._Pictures.ready

    def other(self, frame, i, index):
        done = ready(self, frame, i, index)
        if i == 99:  # What is written is not what was meant.
            for plane in done.planes:
                np.frombuffer(plane, np.uint8)[:] = 16
        return done

    monkeypatch.setattr(exporter._Pictures, "ready", lambda self, frame, i, index: other(self, frame, i, index))
    small = exporter._small
    seen = []

    def before(frame):
        seen.append(1)
        return small(frame) if len(seen) != 8 else small(frame) + 0.5  # The last one that is remembered.

    monkeypatch.setattr(exporter, "_small", before)
    with pytest.raises(IntegrityError) as failure:
        export(info, index, None, tmp_path / "out.mp4", ExportSettings(), quiet)
    assert failure.value.details["checks"]["pictures"] == "failed" and "last picture" in failure.value.hint
    assert not (tmp_path / "out.mp4").exists()


@pytest.mark.parametrize("kind", ["uneven", "late start", "29.97", "23.976"])
@pytest.mark.parametrize("span", [WHOLE, (10, 50)], ids=["whole", "part"])
def test_unusual_but_healthy_timing_passes(tmp_path, kind, span):
    n = 60
    rng = np.random.default_rng(3)
    pts, base, fps = {
        "uneven": (np.cumsum(rng.choice([20, 33, 41, 67, 100], n)).tolist(), Fraction(1, 1000), 30),
        "late start": ([5000 + 40 * k for k in range(n)], Fraction(1, 1000), 25),
        "29.97": ([1001 * k for k in range(n)], Fraction(1, 30000), 30),
        "23.976": ([1001 * k for k in range(n)], Fraction(1, 24000), 24)}[kind]
    source = synth.write_video(tmp_path / f"in{'.mkv' if kind == 'late start' else '.mp4'}", numbered(n), fps=fps,
                               pts=pts, time_base=base)
    info, index = probe(source)
    done = export(info, index, None, tmp_path / f"out{source.suffix}", ExportSettings(quality="very_high"), quiet,
                  span)
    assert done.integrity["state"] == "passed" and done.integrity["timing_ms"] < 1.1
    a, b = span or (0, n)
    made, new = probe(done.path)
    old = (index.pts[a:b] - index.pts[a]) * float(index.time_base)
    assert np.abs(old - (new.pts - new.pts[0]) * float(new.time_base)).max() < 0.0011
    if kind == "uneven":
        assert len(set(np.round(np.diff(old), 3))) > 3, "the uneven lengths are still there"


def test_copying_the_pictures_is_checked_too(healthy, tmp_path):
    done = run(healthy, tmp_path / "copy.mp4", settings={"encoder": "copy", "keep_subtitles": False})
    report = done.integrity
    assert report["state"] == "passed" and report["written"] == N
    assert report["checks"]["pictures"] == "not applicable" and report["pictures_compared"] == 0
    assert report["checks"]["timing"] == "passed"


def test_an_existing_file_survives_a_failed_check(healthy, tmp_path, monkeypatch):
    info, index = probe(healthy)
    target = tmp_path / "out.mp4"
    target.write_bytes(b"an earlier export")
    before = target.stat()
    monkeypatch.setattr(exporter, "_check_tracks", lambda *_a: (_ for _ in ()).throw(
        MediaError(exporter.PROBLEM, "The sound should have 3 packets per track and has none.")))
    with pytest.raises(IntegrityError) as failure:
        export(info, index, None, target, ExportSettings(), quiet, replace=True)
    assert failure.value.details["checks"]["sound"] == "failed"
    after = target.stat()
    assert target.read_bytes() == b"an earlier export" and (after.st_mtime_ns, after.st_size) == (
        before.st_mtime_ns, before.st_size) and not leftovers(tmp_path)


@pytest.mark.parametrize("at", [0.0, 0.6])
def test_stopping_while_the_file_is_checked_saves_nothing(healthy, tmp_path, at):
    target = tmp_path / "out.mp4"
    target.write_bytes(b"an earlier export")

    def stop(stage, fraction):
        if stage == "Checking the result" and fraction == at:
            raise Cancelled

    with pytest.raises(Cancelled):
        run(healthy, target, report=stop, replace=True)
    assert target.read_bytes() == b"an earlier export" and not leftovers(tmp_path)


def test_recovery_of_a_healthy_video_is_a_plain_success(healthy, tmp_path):
    done = run(healthy, tmp_path / "out.mp4", recover=True)
    assert done.integrity["mode"] == "recover" and done.integrity["state"] == "passed" and not done.notes


# -- really damaged files
@pytest.mark.parametrize("which", ["between", "key"])
@pytest.mark.parametrize("span", [WHOLE, (5, 55)], ids=["whole", "part"])
def test_a_decoder_that_passes_over_damage_silently(hevc, tmp_path, which, span):
    """Nothing is patched here: the file is damaged, and the decoder just gives fewer pictures."""
    source = hevc[which]
    there = really_there(source)
    info, index = probe(source)
    a, b = span or (0, len(index))
    gone = [i for i in range(a, b) if i not in there]
    assert len(index) == 60 and gone and len(there) > 30, "the list of frames is whole, and some cannot be had"

    with pytest.raises(IntegrityError) as failure:
        export(info, index, None, tmp_path / "strict.mp4", ExportSettings(), quiet, span)
    assert failure.value.details["recoverable"] and not (tmp_path / "strict.mp4").exists()
    assert f"frame{'s' * (len(gone) > 1)} {gone[0] + 1}" in str(failure.value)

    done = export(info, index, None, tmp_path / "out.mp4", ExportSettings(), quiet, span, recover=True)
    assert done.integrity["missing"] == integrity.spans(gone) and done.integrity["state"] == integrity.WARNINGS
    assert len(probe(done.path)[1]) == b - a - len(gone)


@pytest.mark.parametrize("span", [WHOLE, (5, 55)], ids=["whole", "part"])
def test_a_decoder_that_gives_up_on_damage(tmp_path, span):
    good = synth.write_video(tmp_path / "good.mp4", numbered(60, 6), fps=24, options={"crf": "18", "g": "10"})
    source = damage(good, tmp_path / "bad.mp4", [23], keep=0)
    info, index = probe(source)
    with pytest.raises(IntegrityError) as failure:
        export(info, index, None, tmp_path / "strict.mp4", ExportSettings(), quiet, span)
    assert failure.value.details["recoverable"] and not (tmp_path / "strict.mp4").exists()

    done = export(info, index, None, tmp_path / "out.mp4", ExportSettings(), quiet, span, recover=True)
    report, (a, b) = done.integrity, span or (0, 60)
    assert report["damaged_pieces"] >= 1 and report["state"] == integrity.WARNINGS
    assert report["written"] + report["missing_count"] == b - a and report["missing_count"] >= 1
    assert len(probe(done.path)[1]) == report["written"]
    assert all(a <= x < y <= b for x, y in report["missing"])


def test_words_for_people():
    assert integrity.words([[50, 51]]) == "frame 51"
    assert integrity.words([[40, 45]]) == "frames 41 to 45"
    assert integrity.words([[0, 1], [9, 12]]) == "frames 1, 10 to 12"
    assert integrity.words([[k, k + 1] for k in range(0, 20, 2)]).endswith("and 4 more places")
    assert integrity.spans([5, 3, 4, 9, 9]) == [[3, 6], [9, 10]]


# -- from the window to the file and back: the real engine process, and a really damaged video
def wait(d, seconds=90):
    from PySide6.QtCore import QCoreApplication, QDeadlineTimer

    limit = QDeadlineTimer(seconds * 1000)
    while (d.s.work.queue.running() or d.s.work.queue.waiting()) and not limit.hasExpired():
        QCoreApplication.processEvents()
    QCoreApplication.processEvents()
    assert not d.s.work.queue.running(), "still working"


def test_the_window_refuses_and_then_recovers_when_asked(desk, hevc, tmp_path):
    from cleanframe.desk.queue import DONE, FAILED

    source = tmp_path / "Damaged.mp4"
    source.write_bytes(hevc["between"].read_bytes())
    gone = [i for i in range(60) if i not in really_there(source)]
    d = desk(source, ai=True)
    d.s.prefs.set("autoplay", False)
    target = tmp_path / "done.mp4"
    d.s.work.export(str(target), ExportSettings(), False)
    wait(d)
    (task,) = d.s.work.queue.tasks
    assert task.state == FAILED and not target.exists() and not leftovers(tmp_path)
    assert task.details["recoverable"] and task.details["mode"] == "strict" and not task.recover
    row = d.s.work._tasks()[0]
    assert row["recoverable"] and "could not be read" in row["error"] and not row["partly"]
    said = d.s.notices[-1]
    assert said["action"] == f"queue.recover {task.id}" and "nothing was saved" in said["text"]

    d.s.commands.run(said["action"])  # The button under the message.
    wait(d)
    (task,) = d.s.work.queue.tasks
    assert task.state == DONE and task.recover and target.is_file()
    report = task.reply["integrity"]
    assert report["mode"] == "recover" and report["missing"] == integrity.spans(gone)
    assert len(probe(target)[1]) == 60 - len(gone)
    row = d.s.work._tasks()[0]
    assert row["partly"] and "not in the file" in row["warning"] and not row["recoverable"]
    assert "with frames missing" in d.s.notices[-1]["text"] and d.s.notices[-1]["kind"] == "warn"


def test_recovery_is_asked_for_each_export(desk, healthy, tmp_path):
    d = desk(healthy, ai=True)
    d.s.work.export(str(tmp_path / "one.mp4"), ExportSettings(), False, recover=True)
    d.s.work.export(str(tmp_path / "two.mp4"), ExportSettings(), False)
    assert [t.recover for t in d.s.work.queue.tasks] == [True, False]
    wait(d)
    one, two = d.s.work.queue.tasks
    assert (one.reply["integrity"]["mode"], two.reply["integrity"]["mode"]) == ("recover", "strict")
    assert not d.s.work._tasks()[0]["partly"], "nothing was missing, so nothing is said"
    assert "recover" not in d.s.prefs.get("export_last") and not hasattr(ExportSettings(), "recover")


def test_the_dialog_never_suggests_recovery(desk, healthy):
    from cleanframe.ui.dialogs import ExportDialog

    d = desk(healthy)
    dialog = ExportDialog(None, d.s.info, d.s.index, ["libx264"], False)
    assert not dialog.recover.isChecked() and "shorter" not in dialog.note.text()
    dialog.recover.setChecked(True)
    assert "If frames cannot be read, the file will be shorter" in dialog.note.text()
    assert "recover" not in dialog.remember()
    dialog.deleteLater()


def test_only_a_recoverable_failure_can_be_recovered(desk, healthy, tmp_path):
    from cleanframe.desk.queue import FAILED, Task

    d = desk(healthy)
    q = d.s.work.queue
    for details in ({}, {"recoverable": False}):
        task = Task("export", "Export", "p", "v.mp4", state=FAILED, details=details)
        q.tasks.append(task)
        q.recover(task.id)
        assert task.state == FAILED and not task.recover
        q.tasks.remove(task)


def test_the_command_line(hevc, tmp_path, capsys, monkeypatch):
    from cleanframe.__main__ import main

    monkeypatch.setattr("sys.argv", ["cleanframe", "clean", str(hevc["between"]), str(tmp_path / "out.mp4"),
                                     "--rect", "10,10,30,20", "--engine", "opencv"])
    assert main() == 1
    assert "run it again with --recover" in capsys.readouterr().err and not (tmp_path / "out.mp4").exists()
    monkeypatch.setattr("sys.argv", [*__import__("sys").argv, "--recover"])
    assert main() == 0
    assert "not in the file" in capsys.readouterr().out and (tmp_path / "out.mp4").is_file()
