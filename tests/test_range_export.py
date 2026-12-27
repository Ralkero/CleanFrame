"""Exporting a part of a video: exactly the chosen pictures, with their sound, subtitles and chapters."""

from fractions import Fraction

import av
import numpy as np
import pytest

from cleanframe.errors import Cancelled, CleanFrameError, MediaError
from cleanframe.media import FrameReader, probe
from cleanframe.media import cut as cutting
from cleanframe.media.sound import SoundReader
from cleanframe.pipeline import export as exporter
from cleanframe.pipeline.composite import Compositor
from cleanframe.pipeline.export import export
from cleanframe.pipeline.reconstruct import Engines, Job
from cleanframe.project import ExportSettings

from .clips import clicks, film, onsets


def quiet(stage, fraction):
    pass


def part(source, span, target, **settings):
    info, index = probe(source)
    result = export(info, index, None, target, ExportSettings(**{"quality": "very_high", **settings}), quiet, span)
    return (info, index), probe(target), result


def look(info, index, i):
    with FrameReader(info, index) as reader:
        return reader.frame(i).to_ndarray(format="gray").astype(float)


def same_pictures(old, new, span):
    """The first, the last and one between are the right ones, and closer to it than to its neighbours."""
    a, b = span
    assert len(new[1]) == b - a
    for i in (a, (a + b) // 2, b - 1):
        made = look(*new, i - a)
        off = {k: np.abs(look(*old, k) - made).mean() for k in range(max(0, i - 2), min(len(old[1]), i + 3))}
        assert min(off, key=off.get) == i, (i, off)
    before = (old[1].pts[a:b] - old[1].pts[a]) * float(old[1].time_base)
    after = (new[1].pts - new[1].pts[0]) * float(new[1].time_base)
    assert np.abs(before - after).max() < 0.0011


def heard(info, index, track=0):
    """When the clicks are, in seconds from the first picture."""
    reader = SoundReader(info, index, info.audio[track].index, 48000, 1)
    try:
        return onsets(np.concatenate(list(reader.read(0, round(index.duration * 48000)))), 48000)
    finally:
        reader.close()


def uneven(n):
    rng = np.random.default_rng(5)
    return np.cumsum(np.r_[0, rng.choice([1 / 60, 1 / 30, 1 / 24, 0.1], n - 1)])


@pytest.mark.parametrize("span", [(0, 7), (37, 38), (13, 61), (95, 100)])
@pytest.mark.parametrize("fps,suffix", [(Fraction(24000, 1001), ".mp4"), (Fraction(30000, 1001), ".mkv"),
                                        (25, ".mov"), (60, ".mp4")])
def test_exactly_the_chosen_pictures(tmp_path, fps, suffix, span):
    source = film(tmp_path / f"a{suffix}", fps=fps, gop=40, vcodec_options={"bf": "2"})
    old, new, _ = part(source, span, tmp_path / f"b{suffix}")
    same_pictures(old, new, span)


@pytest.mark.parametrize("how", ["uneven", "late", "both"])
def test_uneven_films_and_films_that_do_not_begin_at_zero(tmp_path, how):
    times = uneven(100) if how != "late" else None
    marks = [1.0, 2.0]
    seconds = float(times[-1]) if times is not None else 4.0
    source = film(tmp_path / "a.mkv", times=times, start=3.0 if how != "uneven" else 0.0, gop=30,
                  tracks=[{"samples": clicks(marks, seconds, 48000), "rate": 48000, "codec": "aac"}])
    old, new, _ = part(source, (20, 70), tmp_path / "b.mkv")
    same_pictures(old, new, (20, 70))
    begin, end = old[1].time(20), old[1].time(70)
    assert heard(*new) == pytest.approx([t - begin for t in marks if begin < t < end], abs=0.002)


@pytest.mark.parametrize("codec,rate,channels,suffix,how,encoder", [
    ("aac", 48000, 2, ".mp4", "encode", "aac"), ("aac", 44100, 1, ".mkv", "encode", "aac"),
    ("aac", 48000, 6, ".mp4", "encode", "aac"), ("ac3", 48000, 6, ".mkv", "encode", "ac3"),
    ("eac3", 48000, 6, ".mp4", "encode", "eac3"), ("libmp3lame", 44100, 2, ".mp4", "encode", "libmp3lame"),
    ("libopus", 48000, 2, ".mkv", "encode", "libopus"), ("libopus", 48000, 6, ".mkv", "encode", "libopus"),
    ("flac", 96000, 2, ".mkv", "exact", "flac"), ("pcm_s16le", 48000, 2, ".mkv", "exact", "pcm_s16le"),
    ("pcm_s24le", 48000, 2, ".mov", "exact", "pcm_s24le"), ("alac", 44100, 2, ".mp4", "exact", "alac")])
def test_sound_is_cut_to_the_sample(tmp_path, codec, rate, channels, suffix, how, encoder):
    marks = [0.5, 1.25, 1.75, 2.5, 3.5]
    source = film(tmp_path / f"a{suffix}", gop=50, tracks=[
        {"samples": clicks(marks, 4.0, rate, channels, hum=0.02), "rate": rate, "codec": codec}])
    span = (23, 77)  # 0.92 to 3.08 s, in the middle of a packet.
    old, new, result = part(source, span, tmp_path / f"b{suffix}")
    plan = cutting.sounds(*old, *span, suffix)[0]
    assert (plan.how, plan.encoder) == (how, encoder)
    assert ("again" in result.sound) == (how == "encode") and ("without loss" in result.sound) == (how == "exact")
    assert heard(*new) == pytest.approx([1.25 - 0.92, 1.75 - 0.92, 2.5 - 0.92], abs=0.0015)
    if how == "exact":  # Every sample as it was, from the first to the last.
        a, b = (SoundReader(*x, x[0].audio[0].index, 0, 0) for x in (old, new))
        n = round(54 / 25 * rate)
        first = round(0.92 * rate)
        was = np.concatenate(list(a.read(first, first + n)))
        now = np.concatenate(list(b.read(0, n + 2000)))
        assert was.any() and np.array_equal(was, now[:n]) and not now[n:].any()
        a.close()
        b.close()


def test_sound_from_the_beginning_is_copied(tmp_path):
    source = film(tmp_path / "a.mp4", tracks=[
        {"samples": clicks([0.5, 1.5, 3.0], 4.0, 48000), "rate": 48000, "codec": "aac"}])
    old, new, result = part(source, (0, 50), tmp_path / "b.mp4")
    assert result.sound == "The sound was copied unchanged."
    assert heard(*new) == pytest.approx([0.5, 1.5], abs=0.0015)
    with av.open(str(source)) as a, av.open(str(tmp_path / "b.mp4")) as b:
        was, now = ([bytes(p) for p in f.demux(audio=0) if p.size] for f in (a, b))
    assert 0 < len(now) < len(was) and now == was[: len(now)]


def test_tracks_that_begin_later_or_end_sooner_and_silences(tmp_path):
    long = clicks([0.5, 1.5, 2.5, 3.5], 4.0, 48000)
    source = film(tmp_path / "a.mkv", tracks=[
        {"samples": long, "rate": 48000, "codec": "aac", "language": "eng", "title": "Main"},
        {"samples": clicks([0.2, 1.0], 1.5, 48000), "rate": 48000, "codec": "aac", "delay": 1.6, "language": "fra"},
        {"samples": clicks([0.5, 1.5], 1.8, 48000), "rate": 48000, "codec": "ac3"},
        {"samples": long, "rate": 48000, "codec": "flac", "holes": [(1.9, 2.3)]}])
    old, new, _ = part(source, (25, 90), tmp_path / "b.mkv")
    info = new[0]
    assert [t.language for t in info.audio][:2] == ["eng", "fra"] and info.audio[0].title == "Main"
    assert [p.how for p in cutting.sounds(*old, 25, 90, ".mkv")] == ["encode", "copy", "encode", "exact"]
    assert heard(*new, 0) == pytest.approx([0.5, 1.5, 2.5], abs=0.002)
    assert heard(*new, 1) == pytest.approx([0.8, 1.6], abs=0.002)
    assert heard(*new, 2) == pytest.approx([0.5], abs=0.002)
    assert heard(*new, 3) == pytest.approx([0.5, 1.5, 2.5], abs=0.002)


def test_a_format_that_cannot_hold_the_sound_gets_one_it_can(tmp_path):
    source = film(tmp_path / "a.mkv", tracks=[
        {"samples": clicks([1.5], 4.0, 48000), "rate": 48000, "codec": "pcm_s16le"}])
    _, new, result = part(source, (25, 75), tmp_path / "b.mp4")
    assert new[0].audio[0].codec in ("flac", "aac") and heard(*new) == pytest.approx([0.5], abs=0.002)
    assert not result.notes


def lines(path, track=0):
    out = []
    with av.open(str(path)) as f:
        for p in f.demux(f.streams.subtitles[track]):
            if p.size:
                a = float(p.pts * p.time_base)
                out.append((round(a, 2), round(a + float(p.duration * p.time_base), 2), bytes(p).decode("utf-8")))
    return out


def test_subtitles_and_chapters_are_cut_and_moved(tmp_path):
    source = film(tmp_path / "a.mkv", tracks=[
        {"samples": clicks([1.5], 4.0, 48000), "rate": 48000, "codec": "aac"}],
        subtitles=[[(0.1, 0.6, "gone"), (0.7, 1.4, "from before"), (1.5, 2.0, "inside"), (2.8, 3.6, "past the end"),
                    (3.7, 3.9, "later")], [(0.2, 3.9, "all the time")]],
        chapters=[(0, 0.8, "One"), (0.8, 2.0, "Two"), (2.0, 4.0, "Three")])
    _, _, result = part(source, (25, 75), tmp_path / "b.mkv")
    assert lines(tmp_path / "b.mkv") == [(0, 0.4, "from before"), (0.5, 1.0, "inside"), (1.8, 2.0, "past the end")]
    assert lines(tmp_path / "b.mkv", 1) == [(0, 2.0, "all the time")]
    with av.open(str(tmp_path / "b.mkv")) as f:
        found = [(float(c["start"] * c["time_base"]), float(c["end"] * c["time_base"]), c["metadata"]["title"])
                 for c in f.chapters()]
        assert not any("DURATION" in k or "NUMBER_OF" in k for s in f.streams for k in s.metadata
                       if s.metadata[k].startswith("00:00:04"))
    assert found == [(0, 1.0, "Two"), (1.0, 2.0, "Three")]
    # Up to 0.4.0-preview.3 this read "sound and subtitles against the source". Only the sound is measured against
    # the source, and only where it can be heard; of the subtitles it is checked that none reaches out of the range.
    assert "that sound and subtitles stay within the range" in result.checked
    assert ("the sound against the source" in result.checked) == (result.integrity["checks"]["sound"] == "passed")

    # Nothing about the parts that are not in it.
    _, new, _ = part(source, (0, 15), tmp_path / "c.mkv")
    assert new[0].chapters == 1 and lines(tmp_path / "c.mkv") == [(0.1, 0.6, "gone")]
    _, new, _ = part(source, (25, 75), tmp_path / "d.mkv", keep_subtitles=False)
    assert not new[0].subtitles


def test_picture_subtitles_that_are_on_when_the_range_begins(tmp_path):
    source = film(tmp_path / "a.mkv", subtitles=[[(0.4, True), (1.6, False), (2.0, True), (2.6, False),
                                                  (3.2, True), (3.6, False)]])
    part(source, (25, 75), tmp_path / "b.mkv")
    with av.open(str(tmp_path / "b.mkv")) as f:
        found = [(round(float(p.pts * p.time_base), 2), cutting._pgs(p)[0]) for p in f.demux(subtitles=0) if p.size]
    assert found == [(0, True), (0.6, False), (1.0, True), (1.6, False)]


def test_ranges_that_make_no_sense_are_refused(tmp_path):
    source = film(tmp_path / "a.mp4", frames=20)
    info, index = probe(source)
    for span in ((5, 5), (8, 3), (-1, 4), (3, 21)):
        with pytest.raises(CleanFrameError, match="range"):
            export(info, index, None, tmp_path / "b.mp4", ExportSettings(), quiet, span)
    with pytest.raises(CleanFrameError, match="replace your original"):
        export(info, index, None, source, ExportSettings(), quiet, (0, 5))
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.mp4"]


def test_stopping_or_failing_leaves_existing_files_alone(tmp_path, monkeypatch):
    source = film(tmp_path / "a.mkv", tracks=[
        {"samples": clicks([1.5], 4.0, 48000), "rate": 48000, "codec": "aac"}])
    target = tmp_path / "b.mkv"
    target.write_bytes(b"something of mine")
    info, index = probe(source)

    def stop(stage, fraction):
        if fraction > 0.3:
            raise Cancelled

    with pytest.raises(Cancelled):
        export(info, index, None, target, ExportSettings(), stop, (10, 80))
    # Sound that ends up somewhere else is noticed.
    real = cutting.Encoded.until

    def late(self, seconds):
        for packet in real(self, seconds):
            packet.pts += 2400
            packet.dts += 2400
            yield packet

    monkeypatch.setattr(cutting.Encoded, "until", late)
    with pytest.raises(MediaError, match="final check") as wrong:
        export(info, index, None, target, ExportSettings(), quiet, (10, 80))
    assert "ms away" in wrong.value.hint
    assert target.read_bytes() == b"something of mine" and len(list(tmp_path.iterdir())) == 2


def test_the_final_check_notices_the_wrong_pictures(tmp_path, monkeypatch):
    source = film(tmp_path / "a.mkv", flashes=[1.0])
    info, index = probe(source)
    real = FrameReader.frames
    monkeypatch.setattr(exporter.FrameReader, "frames", lambda self, a=0, b=None: (
        (i, f) for i, f in real(self, a, b)))
    good = exporter._small
    calls = []

    def small(frame):
        calls.append(1)
        return good(frame) + (0.2 if len(calls) == 1 else 0)

    monkeypatch.setattr(exporter, "_small", small)
    with pytest.raises(MediaError) as wrong:
        export(info, index, None, tmp_path / "b.mkv", ExportSettings(), quiet, (10, 30))
    assert "first picture" in wrong.value.hint


def test_dropping_subtitles_alone_copies_everything_else(tmp_path):
    source = film(tmp_path / "a.mkv", vcodec_options={"bf": "2"}, subtitles=[[(0.5, 1.0, "x")]], tracks=[
        {"samples": clicks([1.5], 4.0, 48000), "rate": 48000, "codec": "aac"}], chapters=[(0, 4, "All")])
    old, new, result = part(source, None, tmp_path / "b.mkv", encoder="copy", keep_subtitles=False)
    with av.open(str(source)) as a, av.open(str(tmp_path / "b.mkv")) as b:
        for kind in ("video", "audio"):
            was, now = ([(bytes(p), round(float(p.pts * p.time_base), 3)) for p in f.demux(**{kind: 0}) if p.size]
                        for f in (a, b))
            assert was == now, kind
    assert not new[0].subtitles and new[0].chapters == 1 and result.encoder == "copy"
    info, index = old
    with pytest.raises(CleanFrameError, match="kept as they are"):
        export(info, index, None, tmp_path / "c.mkv", ExportSettings("copy"), quiet, (3, 9))


def test_only_the_range_is_repaired_and_finished_work_is_used(clip, make_project, tmp_path):
    project, info, index = make_project(clip)
    job = Job(project, info, index, Engines(), quiet)
    done = job.run([(20, 30)])
    pieces = job.found.pieces
    ready = pieces[0].ready.copy()
    assert done.frames_rendered and ready[20:30].all() and not ready[:5].any()
    strict = Compositor(pieces, strict=True)
    assert strict.first_gap(20, 30) is None and strict.first_gap() == 0
    result = export(info, index, strict, tmp_path / "b.mp4", ExportSettings(quality="very_high"), quiet, (20, 30))
    assert (result.first, result.frames) == (20, 10)
    new = probe(tmp_path / "b.mp4")
    with FrameReader(info, index) as reader:
        want = strict.apply(reader.frame(20), 20).frame.to_ndarray(format="gray").astype(float)
    assert np.abs(look(*new, 0) - want).mean() < 1.5
    # Again, with nothing left to make.
    again = Job(project, info, index, Engines(), quiet).run([(20, 30)])
    assert again.frames_rendered == 0
    with pytest.raises(CleanFrameError, match="Frame 16"):
        first = int(np.argmax(ready)) - 1
        assert first < 15 or not ready[15]
        export(info, index, strict, tmp_path / "c.mp4", ExportSettings(), quiet, (15, 30))
