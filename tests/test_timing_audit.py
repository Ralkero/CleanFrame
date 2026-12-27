"""CF-13: what a file says about the times of its pictures is kept as it came, beside the list of frames.

The list of frames holds each time once and in order; that is what a timeline needs. A picture that is in a file twice,
has no time, or comes out of order is not in such a list, so the list alone cannot show that a file is not right. What
the file gave is counted before the list is made (``FrameIndex.audit``), and the check of an exported file reads that.

The files here are real ones. What each holds is asked of a plain decoder, and of ffprobe where it is installed,
before anything is concluded: files of some kinds put times right when they are written. Where no file can hold
something (a picture without a time, inside a file that keeps times), the test says so and works on the decoder's
answer instead. Numbers as in the list of the audit (F01 … F21)."""

# ruff: noqa: F811
import importlib
import json
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path

import av
import numpy as np
import pytest

import cleanframe.pipeline.export as exporter
from cleanframe.errors import CleanFrameError, MediaError
from cleanframe.evaluation import synth
from cleanframe.media import probe
from cleanframe.media.probe import FrameIndex
from cleanframe.pipeline.export import export
from cleanframe.pipeline.integrity import PASSED, WARNINGS, IntegrityError
from cleanframe.project import ExportSettings

from .clips import film, remuxed, shown, stamped
from .test_export_integrity import numbered, quiet

probing = importlib.import_module("cleanframe.media.probe")  # ``cleanframe.media.probe`` is the function.
N = 24
EVEN = list(range(N))
TWICE = [*range(10), 9, *range(10, N - 1)]  # The eleventh picture has the time of the tenth.
SWAPPED = [*range(10), 11, 10, *range(12, N)]
AUDITED = not hasattr(probing, "timing_audit")  # The version that was audited kept no such record.


def ffprobe(path) -> list | None:
    """The times of the pictures, by a program that shares no code with CleanFrame. None if it is not installed."""
    tool = shutil.which("ffprobe")
    if tool is None:
        return None
    out = subprocess.run([tool, "-v", "error", "-select_streams", "v:0", "-show_entries", "frame=pts", "-of", "json",
                          str(path)], capture_output=True, text=True, timeout=120)
    return [f.get("pts") for f in json.loads(out.stdout)["frames"]]


def held(path, n, duplicates=0, ordered=True) -> list:
    """Make sure, without CleanFrame, that the file holds what the test is about."""
    times = shown(path)
    assert len(times) == n and len(times) - len(set(times)) == duplicates, times
    assert (times == sorted(times)) == ordered, times
    other = ffprobe(path)
    if other is not None:
        assert other == times, "ffprobe and PyAV see the same file"
    return times


def stored(path) -> list:
    """The times in the file's own list of pictures, without decoding any."""
    with av.open(str(path)) as source:
        return [p.pts for p in source.demux(source.streams.video[0]) if p.size]


def failed(caught) -> tuple[str, str]:
    """Which check an export failed, and what it says about it."""
    exc = caught.value if hasattr(caught, "value") else caught
    (check,) = [k for k, v in exc.details["checks"].items() if v == "failed"]
    return check, exc.hint


def audit(path) -> dict:
    return probe(path)[1].audit


def timing(info) -> list[str]:
    return [w for w in info.warnings if w.startswith("The times of this video's pictures are not in order")]


def run(source, target, settings=None, span=None, **more):
    info, index = probe(source)
    return export(info, index, None, target, settings or ExportSettings(quality="very_high"), quiet, span, **more)


@pytest.fixture(scope="module")
def plain(tmp_path_factory):
    """A healthy video without sound, so that a changed copy of its export differs in nothing but the pictures."""
    return synth.write_video(tmp_path_factory.mktemp("plain") / "plain.mp4", numbered(N), fps=24, audio=False)


def spoil(monkeypatch, how):
    """Change the new file after it is written and before it is checked: the check then meets a real file that is
    not what was asked for. Returns a dictionary that says what the file held."""
    real, seen = exporter._validate, {}

    def validate(partial, *rest):
        partial = Path(partial)
        old = partial.with_name("before-" + partial.name)
        partial.replace(old)
        try:
            how(old, partial)
        finally:
            old.unlink()
        if seen.get("readable", True):
            seen["times"], seen["stored"] = shown(partial), stored(partial)
        return real(partial, *rest)

    monkeypatch.setattr(exporter, "_validate", validate)
    return seen


# -- F01, F02, F19: a time twice
def test_f01_two_pictures_with_one_time(tmp_path):
    path = stamped(tmp_path / "twice.mkv", TWICE)
    times = held(path, N, duplicates=1)
    info, index = probe(path)
    assert index.pts.tolist() == sorted(set(times)) and len(index) == N - 1, "the list of frames is what it was"
    a = index.audit
    assert (a["method"], a["raw"], a["duplicate"], a["normalized"]) == ("decoded", N, 1, N - 1)
    assert a["out_of_order"] == 0 == a["missing_pts"] and not a["truncated"] and not index.sound()
    assert a["examples"] == [{"picture": 10, "pts": times[10], "what": "a time that an earlier picture has"}]
    (told,) = timing(info)
    assert "1 picture has the same time as an earlier one" in told
    assert f"shows {N - 1} frames, each time once and in order, of the {N} pictures in the file" in told


def test_f02_the_files_own_list_shows_it_and_is_not_taken_for_the_answer(tmp_path):
    """A time twice in the list of the file: the quick way of reading ends there, and every picture is decoded."""
    a = audit(stamped(tmp_path / "twice.mkv", TWICE))
    assert a["packets"] == {"count": N, "missing_pts": 0, "duplicate": 1} and a["method"] == "decoded"
    healthy = audit(stamped(tmp_path / "even.mkv", EVEN))
    assert healthy["packets"] == {"count": N, "missing_pts": 0, "duplicate": 0} and healthy["method"] == "packets"


def test_f11_f19_a_picture_twice_in_a_new_file_whose_list_of_frames_looks_right(plain, tmp_path, monkeypatch):
    """One picture more than was written, at the time of another one. The list of frames of such a file is the same
    as that of a right one: every time once, in order, as many as were written. Up to 0.4.0-preview.3 that list was
    all that the checks of the count and of the order looked at, and they passed."""
    seen = spoil(monkeypatch, lambda old, new: stamped(new, [*range(10), 9, *range(10, N)], size=(64, 48)))
    with pytest.raises(IntegrityError) as caught:
        run(plain, tmp_path / "out.mkv")
    times = seen["times"]
    assert len(times) == N + 1 and len(set(times)) == N, "a plain decoder shows 25 pictures at 24 times"
    assert failed(caught) == ("frames", f"{N} frames were written and the file has {N + 1} pictures, 1 at a time that "
                                        "another one has.")
    assert not (tmp_path / "out.mkv").exists() and not list(tmp_path.glob("*exporting*"))
    info, index = probe(stamped(tmp_path / "again.mkv", [*range(10), 9, *range(10, N)]))
    assert len(index) == N and (np.diff(index.pts) > 0).all(), "the list alone shows nothing"
    assert index.audit["raw"] == N + 1 and index.audit["duplicate"] == 1 and not index.sound()


@pytest.mark.parametrize("copies", [1, 3])
def test_f11_a_picture_stored_twice_in_the_new_file(plain, tmp_path, monkeypatch, copies):
    """The pictures of the export itself, some of them stored a second time. What a decoder makes of that differs
    (it may show the picture twice, pass over it, or lose another one for it), so the file's own list counts too."""
    places = set(range(8, 8 + copies))
    seen = spoil(monkeypatch, lambda old, new: remuxed(old, new, twice=places))
    with pytest.raises(IntegrityError) as caught:
        run(plain, tmp_path / "out.mkv")
    assert len(seen["stored"]) == N + copies and len(set(seen["stored"])) == N, "the file really held them twice"
    check, said = failed(caught)
    assert check == "frames" and said.startswith(f"{N} frames were written and the file ")
    assert not (tmp_path / "out.mkv").exists() and not list(tmp_path.glob("*exporting*"))
    a = audit(remuxed(plain, tmp_path / "again.mkv", twice=places))
    assert a["packets"] == {"count": N + copies, "missing_pts": 0, "duplicate": copies} and a["method"] == "decoded"


def test_f19_a_picture_twice_and_another_one_gone(plain, tmp_path, monkeypatch):
    """As many pictures as were written, and still not the ones."""
    seen = spoil(monkeypatch, lambda old, new: remuxed(old, new, twice={8}, without={N - 1}))
    with pytest.raises(IntegrityError) as caught:
        run(plain, tmp_path / "out.mkv")
    assert len(seen["stored"]) == N and len(set(seen["stored"])) == N - 1
    check, said = failed(caught)
    assert check == "frames" and (f"the file has {N - 1}" in said or f"stores {N} pictures, 1 at a time" in said)


# -- F03: pictures without a time
def test_f03_a_bare_stream_whose_pictures_have_no_time(tmp_path):
    """A real file: H.264 without anything around it. No picture of it says when it is shown."""
    path = tmp_path / "bare.h264"
    with av.open(str(path), "w") as out:
        v = out.add_stream("libx264", rate=24)
        v.width, v.height, v.pix_fmt = 160, 120, "yuv420p"
        for k in range(12):
            frame = av.VideoFrame.from_ndarray(np.full((120, 160, 3), k * 20, np.uint8), format="rgb24")
            frame.pts = k
            out.mux(v.encode(frame))
        out.mux(v.encode(None))
    times = shown(path)
    assert len(times) == 12 and set(times) == {None}
    with pytest.raises(MediaError) as caught:
        probe(path)
    assert "has 12 pictures, and none of them says when it is shown" in str(caught.value)
    assert "MP4 or MKV" in caught.value.hint


def test_f03_some_pictures_without_a_time(tmp_path, monkeypatch):
    """No file that keeps times can be written with a picture that has none: MKV, MP4, MOV, NUT, MPEG-TS and AVI all
    fill it in. So this is the decoder's answer, changed on its way: one picture comes without a time."""
    path = stamped(tmp_path / "twice.mkv", TWICE)  # A file that is read by decoding.
    real = probing._decoded_times

    def decoded(*a):
        raw, broke = real(*a)
        raw[4] = None
        return raw, broke

    monkeypatch.setattr(probing, "_decoded_times", decoded)
    info, index = probe(path)
    a = index.audit
    assert (a["raw"], a["missing_pts"], a["duplicate"], a["normalized"]) == (N, 1, 1, N - 2)
    assert a["examples"][0] == {"picture": 4, "pts": None, "what": "no time"}
    assert "1 picture has no time" in timing(info)[0] and not index.sound()


def test_f03_a_new_file_with_a_picture_without_a_time_is_not_passed(plain, tmp_path, monkeypatch):
    """The same for the check of an export, where it matters: one picture more than the list of frames shows."""
    real = probing.timing_audit

    def one_untimed(raw, normalized, method, truncated=False):
        return real([*raw, None], normalized, method, truncated)

    def with_one_untimed(path, *a, **k):
        info, index = probe(path, *a, **k)
        if ".exporting-" in Path(path).name:
            index.audit = one_untimed(index.pts.tolist(), len(index), "decoded")
        return info, index

    monkeypatch.setattr(exporter, "probe", with_one_untimed)
    with pytest.raises(IntegrityError) as caught:
        run(plain, tmp_path / "out.mkv")
    assert failed(caught) == ("frames", f"{N} frames were written and the file has {N + 1} pictures, 1 without a "
                                        "time.")


# -- F04 to F09, F21: videos that are right, and stay welcome
def bframes(path, **more):
    return film(path, frames=48, codec="libx264", gop=24, vcodec_options={"bf": "3", "b-pyramid": "normal"}, **more)


def uneven(n=40):
    rng = np.random.default_rng(3)
    return np.cumsum([0, *rng.choice([1 / 60, 1 / 30, 1 / 24, 0.1], n - 1)]).tolist()


HEALTHY = {
    "f04 b-frames mp4": lambda d: bframes(d / "b.mp4"),
    "f04 b-frames mkv": lambda d: bframes(d / "b.mkv"),
    "f04 b-frames hevc": lambda d: film(d / "b265.mp4", frames=48, codec="libx265",
                                        vcodec_options={"x265-params": "log-level=none:bframes=4"}),
    "f05 uneven mkv": lambda d: film(d / "vfr.mkv", frames=40, times=uneven()),
    "f05 uneven mp4": lambda d: film(d / "vfr.mp4", frames=40, times=uneven()),
    "f07 late start ts": lambda d: stamped(d / "late.ts", [1000 + k for k in range(N)]),
    "f07 late start mkv": lambda d: film(d / "late.mkv", frames=40, start=7.5),
    "f08 29.97": lambda d: film(d / "ntsc.mp4", frames=40, fps=Fraction(30000, 1001)),
    "f08 23.976": lambda d: film(d / "film.mkv", frames=40, fps=Fraction(24000, 1001)),
    "f08 59.94 b-frames": lambda d: bframes(d / "fast.mp4", fps=Fraction(60000, 1001)),
    "f21 mpeg4 avi": lambda d: stamped(d / "plain.avi", EVEN),
    "f21 mpeg4 mov": lambda d: stamped(d / "plain.mov", EVEN),
    "f21 vp9 webm": lambda d: film(d / "v.webm", frames=30, codec="libvpx-vp9",
                                   vcodec_options={"deadline": "realtime"}),
    "f21 mpeg2 b-frames": lambda d: synth.write_video(d / "m2.mpg", numbered(30), fps=24, codec="mpeg2video",
                                                      options={"bf": "2"}, audio=False),
}


@pytest.mark.parametrize("kind", list(HEALTHY))
def test_f04_to_f08_f21_healthy_videos_open_without_a_word_and_export(tmp_path, kind):
    path = HEALTHY[kind](tmp_path)
    times = [t for t in shown(path)]
    assert len(set(times)) == len(times) and times == sorted(times), "a healthy file, by a plain decoder"
    info, index = probe(path)
    a = index.audit
    assert index.sound() and timing(info) == [] and index.pts.tolist() == times
    assert a["method"] == "packets", "and read the quick way: nothing was decoded to learn this"
    assert (a["raw"], a["duplicate"], a["out_of_order"], a["missing_pts"]) == (len(times), 0, 0, 0)
    if "b-frames" in kind:
        assert a["codec_reorders"] and a["stored_ahead"] >= 1, "its pictures are stored in another order"
    done = run(path, tmp_path / "out.mkv")
    assert done.integrity["state"] == PASSED and done.integrity["written"] == len(times)
    assert done.integrity["source_timing"]["method"] == "packets"
    out = held(tmp_path / "out.mkv", len(times))
    assert len(out) == len(times)


def test_f04_the_bound_for_stored_order_holds_for_the_longest_reordering(tmp_path):
    """Sixteen pictures held back is the most a codec allows. x264 with as many B-frames as it takes stays within."""
    path = film(tmp_path / "deep.mkv", frames=80, codec="libx264", gop=80,
                vcodec_options={"bf": "16", "b-pyramid": "normal", "b-adapt": "0", "preset": "medium"})
    a = audit(path)
    assert a["method"] == "packets" and 1 <= a["stored_ahead"] <= probing.REORDER and a["codec_reorders"]


def test_f06_a_video_that_begins_before_zero(tmp_path):
    """MP4 keeps pictures before its beginning and says that they are not shown. They are not frames of the video,
    and not a fault of it."""
    path = stamped(tmp_path / "early.mp4", [k - 3 for k in range(N)])
    times = shown(path)
    assert len(times) == N - 3 and times == sorted(times), "a plain decoder leaves them out as well"
    info, index = probe(path)
    assert len(index) == N - 3 and index.sound() and timing(info) == []
    assert run(path, tmp_path / "out.mkv").integrity["state"] == PASSED
    # Times below zero as such, which no kind of file here hands on, are nothing unusual to the list of frames.
    below = FrameIndex(np.array([-200, -100, 0, 100]), Fraction(1, 1000))
    assert below.sound() and below.lookup(-100) == 1 and below.at_time(0.1) == 1 and below.time(4) == 0.4
    if not AUDITED:
        assert probing.timing_audit([-200, -100, 0, 100], 4, "decoded")["out_of_order"] == 0


def test_f09_times_that_would_fall_together_in_the_new_file(tmp_path):
    """Two pictures a ninth of a millisecond apart, into a kind of file that counts in whole milliseconds. Whatever
    the export does, it does not pass with two pictures at one time or with one of them gone."""
    close = [0, 3000, 3010, 6000, 9000, 12000, 15000, 18000]
    path = synth.write_video(tmp_path / "close.ts", numbered(8), pts=close, time_base=Fraction(1, 90000),
                             options={"bf": "0"}, audio=False)
    assert [t - shown(path)[0] for t in shown(path)] == close
    for name in ("out.mkv", "out.mp4"):
        try:
            done = run(path, tmp_path / name)
        except IntegrityError as exc:
            assert failed(exc)[0] in ("frames", "order", "timing") and not (tmp_path / name).exists()
            continue
        out = held(tmp_path / name, 8)
        assert done.integrity["state"] == PASSED and len(set(out)) == 8


# -- F10, F12, F13: the new file is short, in the wrong order, or broken off
def test_f10_a_picture_missing_from_the_middle_of_the_new_file(plain, tmp_path, monkeypatch):
    seen = spoil(monkeypatch, lambda old, new: remuxed(old, new, without={N - 2}))
    with pytest.raises(IntegrityError) as caught:
        run(plain, tmp_path / "out.mkv")
    assert len(seen["times"]) == N - 1
    assert failed(caught) == ("frames", f"{N} frames were written and the file has {N - 1} pictures.")


def test_f12_pictures_out_of_order(tmp_path):
    path = stamped(tmp_path / "swapped.mkv", SWAPPED)
    times = held(path, N, ordered=False)
    info, index = probe(path)
    a = index.audit
    assert index.pts.tolist() == sorted(times), "the list of frames is in order, as it has to be"
    assert (a["method"], a["raw"], a["out_of_order"], a["duplicate"], a["normalized"]) == ("decoded", N, 1, 0, N)
    assert a["stored_ahead"] == 1 and not a["codec_reorders"], "a codec that stores pictures in the order of showing"
    assert a["examples"][0]["what"] == "an earlier time than the picture before it" and not index.sound()
    assert "1 picture comes with an earlier time than the one before it" in timing(info)[0]


def test_f12_a_new_file_with_pictures_out_of_order(plain, tmp_path, monkeypatch):
    seen = spoil(monkeypatch, lambda old, new: stamped(new, SWAPPED, size=(64, 48)))
    with pytest.raises(IntegrityError) as caught:
        run(plain, tmp_path / "out.mkv")
    assert seen["times"] != sorted(seen["times"]) and len(set(seen["times"])) == N
    assert failed(caught)[0] == "order"
    assert caught.value.details["checks"]["frames"] == PASSED, "all of them are there"


def test_f12_times_before_the_order_of_decoding_are_looked_into(tmp_path, monkeypatch):
    """With a codec that stores pictures in another order the file's list cannot show a swap. One thing it can show:
    a picture that would be shown before it can be decoded. Then every picture is decoded. FFmpeg refuses to write
    such a file (MKV, NUT and MPEG-TS were tried), so the list of a healthy one is changed as it is read."""
    path = bframes(tmp_path / "b.mkv")
    assert audit(path)["method"] == "packets"
    real = probing.open_input

    class Odd:
        def __init__(self, inner):
            self.inner, self.streams = inner, inner.streams

        def __enter__(self):
            self.inner.__enter__()
            return self

        def __exit__(self, *a):
            return self.inner.__exit__(*a)

        def demux(self, *a):
            for n, packet in enumerate(self.inner.demux(*a)):
                if packet.size and n == 20:
                    packet.dts = packet.pts + 500
                yield packet

        def __getattr__(self, name):
            return getattr(self.inner, name)

    monkeypatch.setattr(probing, "open_input", lambda p: Odd(real(p)))
    a = audit(path)
    assert a["method"] == "decoded" and a["raw"] == 48 == a["normalized"] and a["out_of_order"] == 0


@pytest.mark.parametrize("ext", ["mkv", "ts", "avi"])
def test_f13_a_video_that_breaks_off(tmp_path, ext):
    """The readers give no sign that a file of these kinds ends early: it is a shorter video. What can be read opens
    and is exported, and nothing is claimed about the rest."""
    whole = stamped(tmp_path / f"whole.{ext}", list(range(60)))
    cut = tmp_path / f"cut.{ext}"
    cut.write_bytes(whole.read_bytes()[: int(whole.stat().st_size * 0.6)])
    times = shown(cut)
    assert 20 < len(times) < 60
    info, index = probe(cut)
    a = index.audit
    assert len(index) == len(times) == a["raw"] == a["normalized"] and a["duplicate"] == 0
    assert isinstance(a["truncated"], bool)
    if ext == "avi":
        assert a["declared_frames"] == 60, "what the file says of itself is kept beside what could be read"
    done = run(cut, tmp_path / "out.mkv")
    assert done.integrity["written"] == len(times) and len(held(tmp_path / "out.mkv", len(times))) == len(times)


def test_f13_a_new_file_that_breaks_off(plain, tmp_path, monkeypatch):
    def cut(old, new):
        new.write_bytes(old.read_bytes()[: int(old.stat().st_size * 0.5)])

    seen = spoil(monkeypatch, cut)
    seen["readable"] = False
    with pytest.raises(CleanFrameError):
        run(plain, tmp_path / "out.mkv")
    assert not (tmp_path / "out.mkv").exists()


def test_f13_reading_that_ends_with_an_error_is_kept(tmp_path, monkeypatch):
    """Where a reader does say that a file broke off, that is kept. Controlled: the decoder gives up after 9."""
    path = stamped(tmp_path / "twice.mkv", TWICE)
    monkeypatch.setattr(probing, "_decoded_times", lambda *a: (list(range(0, 9 * 42, 42)), True))
    info, index = probe(path)
    assert index.audit["truncated"] and not index.sound() and "the file breaks off before its end" in timing(info)[0]


# -- F14: files that have to be decoded to learn their times
@pytest.mark.parametrize("times,what", [(TWICE, "duplicate"), (SWAPPED, "out_of_order")])
def test_f14_a_file_that_is_read_by_decoding(tmp_path, times, what):
    """No healthy file that needs this could be written with the kinds of file FFmpeg makes here, so these are the two
    that do need it. Both go the way that used to end in ``sorted(set(...))``."""
    path = stamped(tmp_path / "odd.mkv", times)
    info, index = probe(path)
    assert index.audit["method"] == "decoded" and index.audit[what] == 1
    assert index.pts.tolist() == sorted(set(shown(path)))
    # It opens, plays and can be looked at as before: the list of frames is the same as it always was.
    assert len(index) == len(set(times)) and index.at_time(index.time(5)) == 5


# -- F15 to F18: exports
def test_f15_copied_pictures_are_checked_the_same_way(plain, tmp_path, monkeypatch):
    done = run(plain, tmp_path / "copy.mp4", ExportSettings(encoder="copy"))
    # H.264 stores pictures in another order than it shows them, so the new file is decoded to know the order.
    assert done.integrity["state"] == PASSED and done.integrity["evidence"]["frames"] == {
        "kind": "counted", "method": "decoded", "pictures": N}
    assert done.integrity["copied"] and done.integrity["checks"]["decoding"] == "not applicable"
    assert held(tmp_path / "copy.mp4", N)
    seen = spoil(monkeypatch, lambda old, new: remuxed(old, new, twice={5}))
    with pytest.raises(IntegrityError) as caught:
        run(plain, tmp_path / "bad.mkv", ExportSettings(encoder="copy"))
    assert len(seen["stored"]) == N + 1 and failed(caught)[0] == "frames"


@pytest.mark.parametrize("times", [TWICE, SWAPPED], ids=["twice", "swapped"])
@pytest.mark.parametrize("recover", [False, True], ids=["strict", "recover"])
def test_f15_a_video_that_cannot_be_copied_right_is_not_copied(tmp_path, times, recover):
    """Up to 0.4.0-preview.3 a recovery export that copied the pictures of a video with one time twice wrote all 24,
    said 23, and passed every check. A copy cannot leave the picture out, so it is refused, with a way on."""
    path = stamped(tmp_path / "odd.mkv", times)
    with pytest.raises(CleanFrameError) as caught:
        run(path, tmp_path / "copy.mkv", ExportSettings(encoder="copy"), recover=recover)
    assert "cannot be copied as they are" in str(caught.value) or "cannot be read reliably" in str(caught.value)
    assert not (tmp_path / "copy.mkv").exists() and not list(tmp_path.glob("*exporting*"))


def test_f16_an_encoded_export_says_how_it_was_checked(plain, tmp_path):
    done = run(plain, tmp_path / "out.mp4")
    proof = done.integrity["evidence"]
    # Every picture of the new file was decoded: its codec stores them in another order than they are shown in,
    # so its list of pictures alone could not say in which order they come.
    assert proof["frames"] == {"kind": "counted", "method": "decoded", "pictures": N}
    assert proof["order"]["method"] == "decoded" == proof["timing"]["method"]
    assert not done.integrity["copied"] and done.integrity["checks"]["decoding"] == PASSED
    assert done.integrity["counts"]["in_file"] == N
    assert done.integrity["source_timing"] == {"method": "packets", "raw": N, "missing_pts": 0, "duplicate": 0,
                                               "out_of_order": 0, "truncated": False, "normalized": N}
    from cleanframe.pipeline import integrity

    said = {f["key"]: f["detail"] for f in integrity.findings(done.integrity, done=True)}
    assert said["order"] == ("The time of every frame of the file was looked at: each has one of its own. Every "
                             "picture of the file was decoded for this, and they came in that order.")


def test_f17_a_part_of_a_video(plain, tmp_path, monkeypatch):
    done = run(plain, tmp_path / "part.mkv", span=(6, 18))
    assert done.integrity["state"] == PASSED and len(held(tmp_path / "part.mkv", 12)) == 12
    seen = spoil(monkeypatch, lambda old, new: remuxed(old, new, twice={4}))
    with pytest.raises(IntegrityError) as caught:
        run(plain, tmp_path / "bad.mkv", span=(6, 18))
    assert len(seen["stored"]) == 13 and len(set(seen["stored"])) == 12
    assert failed(caught)[0] == "frames" and failed(caught)[1].startswith("12 frames were written and the file ")


@pytest.mark.parametrize("times,key,missing", [(TWICE, "repeated", 0), (SWAPPED, "late", 1)], ids=["twice", "swapped"])
def test_f18_recovery_from_a_video_with_odd_times_says_what_is_in_the_file(tmp_path, times, key, missing):
    path = stamped(tmp_path / "odd.mkv", times)
    info, index = probe(path)
    with pytest.raises(IntegrityError):
        export(info, index, None, tmp_path / "strict.mkv", ExportSettings(quality="very_high"), quiet)
    assert not (tmp_path / "strict.mkv").exists()
    done = export(info, index, None, tmp_path / "out.mkv", ExportSettings(quality="very_high"), quiet, recover=True)
    rec = done.integrity
    assert rec["state"] == WARNINGS and rec[key] and rec["missing_count"] == missing
    wrote = len(index) - missing
    assert rec["written"] == wrote and sum(b - a for a, b in rec["kept"]) == wrote
    assert rec["counts"]["in_file"] == wrote and len(held(tmp_path / "out.mkv", wrote)) == wrote
    told = rec["source_timing"]
    assert told["method"] == "decoded" and told["raw"] == N and told["normalized"] == len(index)
    assert told["duplicate" if key == "repeated" else "out_of_order"] == 1


# -- F20: the finished file, asked without CleanFrame
def test_f20_the_finished_file_by_other_eyes(tmp_path):
    source = bframes(tmp_path / "b.mp4")
    for name, settings in (("enc.mp4", None), ("enc.mkv", None), ("copy.mp4", ExportSettings(encoder="copy"))):
        done = run(source, tmp_path / name, settings)
        times = held(tmp_path / name, 48)
        if ffprobe(tmp_path / name) is None:
            pytest.skip("ffprobe is not installed; PyAV alone looked at the file")
        with av.open(str(tmp_path / name)) as c:
            base = c.streams.video[0].time_base
        gaps = np.diff([float(t * base) for t in times])
        assert np.allclose(gaps, 1 / 25, atol=0.0011) and done.integrity["counts"]["in_file"] == 48


# -- the record itself
def test_the_record_stays_small_and_counts_everything():
    raw = [k // 2 for k in range(200_000)] + [None] * 50 + [5]
    a = probing.timing_audit(raw, 100_000, "decoded")
    assert (a["raw"], a["duplicate"], a["missing_pts"]) == (200_051, 100_001, 50)
    assert len(a["examples"]) == 12 and len(json.dumps(a)) < 1500


def test_an_index_made_from_a_list_claims_nothing():
    index = FrameIndex(np.arange(10), Fraction(1, 24))
    assert index.audit["method"] == "given" and index.audit["raw"] == 10 and index.sound()
    assert probing.timing_words(index.audit) == ""
