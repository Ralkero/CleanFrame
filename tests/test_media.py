import hashlib
from fractions import Fraction
from pathlib import Path

import av
import numpy as np
import pytest

from cleanframe.errors import CleanFrameError, MediaError
from cleanframe.evaluation import synth
from cleanframe.media import FrameReader, YuvCodec, planar_format, probe
from cleanframe.media.color import planes, to_display_rgb, to_planar
from cleanframe.media.writer import supports
from cleanframe.pipeline import export as exporter
from cleanframe.pipeline.composite import Compositor
from cleanframe.pipeline.export import export
from cleanframe.pipeline.reconstruct import Engines, Job
from cleanframe.project import ExportSettings


def quiet(stage, fraction):
    pass


def repair(project, info, index):
    job = Job(project, info, index, Engines(), quiet)
    job.run([(0, len(index))])
    return job.found.pieces


def run(project, info, index, target, report=quiet, **more):
    compositor = Compositor(repair(project, info, index), strict=True)
    return export(info, index, compositor, target, project.export, report, **more)


def audio_packets(path):
    with av.open(str(path)) as c:
        return [(hashlib.md5(bytes(p)).hexdigest(), float(p.pts * p.time_base))
                for p in c.demux(audio=0) if p.size]


def test_probe_and_every_seek_lands_on_the_right_frame(clip):
    info, index = probe(clip)
    assert (info.width, info.height, len(index)) == (426, 240, 50)
    assert not index.is_variable and index.duration == pytest.approx(50 / 30, abs=1e-3)
    with av.open(str(clip)) as c:
        truth = [f.to_ndarray(format="gray").copy() for f in c.decode(video=0)]
    with FrameReader(info, index) as reader:
        for i in (0, 49, 7, 8, 9, 31, 30, 29, 48, 1, 12, 47):
            assert np.array_equal(reader.frame(i).to_ndarray(format="gray"), truth[i]), i
        assert [i for i, _ in reader.frames(20, 33)] == list(range(20, 33))
        assert [i for i, _ in reader.frames(33, 35)] == [33, 34]


@pytest.mark.parametrize("fmt", ["yuv420p", "yuv444p", "yuv422p10le", "yuv420p10le"])
@pytest.mark.parametrize("matrix,full", [(1, False), (5, True), (9, False)])
def test_colour_round_trip_and_display_agree(fmt, matrix, full, rng):
    frame = av.VideoFrame(64, 48, fmt)
    frame.colorspace, frame.color_range = matrix, 2 if full else 1
    unit = 4 if "10" in fmt else 1
    for p, mid in zip(planes(frame), (120, 128, 128), strict=True):
        p[:] = mid * unit
        p[:, ::2] += 3 * unit
    codec, yuv = YuvCodec.for_frame(frame), planes(frame)
    before = [p.copy() for p in yuv]
    rgb = codec.crop_rgb(yuv, 8, 8, 32, 24)
    # The outermost pixels interpolate chroma from beyond the crop. The screen version of 10-bit video rounds each
    # plane to 8 bits first, which costs up to one more level.
    inside = np.s_[2:-2, 2:-2]
    assert np.abs(to_display_rgb(frame)[8:32, 8:40][inside] - (rgb * 255)[inside]).max() <= 1.01 + (unit > 1)
    codec.blend(yuv, 8, 8, rgb, np.ones((24, 32), np.float32))
    # Subsampled chroma is resampled on the way, so only luma is exact.
    assert np.abs(yuv[0].astype(int) - before[0]).max() <= (1 if "444" in fmt else 3 * unit)


def test_only_masked_samples_change_before_encoding(clip, make_project):
    project, info, index = make_project(clip, start=10, stop=30)
    pieces = repair(project, info, index)
    compositor = Compositor(pieces, strict=True)
    allowed = np.zeros((info.height, info.width), bool)
    x, y, w, h = 100, 180, 220, 40  # The paint, 2 pixels of expansion, 2 of feather, and rounding.
    allowed[y - 5 : y + h + 5, x - 5 : x + w + 5] = True
    with FrameReader(info, index) as reader:
        for i, frame in reader.frames(0, len(index)):
            before = [p.copy() for p in planes(frame)]
            after = planes(compositor.apply(frame, i).frame)
            assert np.array_equal(before[0][~allowed], after[0][~allowed])
            changed = any(not np.array_equal(a, b) for a, b in zip(before, after, strict=True))
            assert changed == (10 <= i < 30), i


def test_export_keeps_frames_timing_and_exact_audio(clip, make_project, tmp_path):
    project, info, index = make_project(clip)
    result = run(project, info, index, tmp_path / "out.mp4")
    new, new_index = probe(result.path)
    assert len(new_index) == len(index) and new.codec == "h264"
    assert audio_packets(clip) == audio_packets(result.path)
    assert not list(tmp_path.glob("*exporting*"))


def test_export_keeps_the_last_frames_when_the_sound_track_comes_first(clip, make_project, tmp_path):
    """The decoder holds back the last pictures until it is told that the video ends."""
    swapped = tmp_path / "sound first.mp4"
    with av.open(str(clip)) as source, av.open(str(swapped), "w") as out:
        tracks = {s.index: out.add_stream_from_template(s) for s in (source.streams.audio[0], source.streams.video[0])}
        for packet in source.demux():
            if packet.size:
                packet.stream = tracks[packet.stream.index]
                out.mux(packet)
    with av.open(str(swapped)) as c:
        assert [s.type for s in c.streams] == ["audio", "video"]
    project, info, index = make_project(swapped)
    result = run(project, info, index, tmp_path / "out.mp4")
    assert result.frames == len(index) == len(probe(result.path)[1]) == 50 and not result.notes
    assert audio_packets(swapped) == audio_packets(result.path)


def test_export_never_touches_other_files_and_leaves_none_behind(clip, make_project, tmp_path, monkeypatch):
    project, info, index = make_project(clip)
    mine = [tmp_path / n for n in ("out.partial.mp4", "out.exporting-abc.mp4", "out.part")]
    for path in mine:
        path.write_bytes(b"mine")
    target = tmp_path / "out.mp4"
    target.write_bytes(b"an earlier export")
    real = exporter.VideoWriter.write

    def fail(self, frame):
        raise RuntimeError("stopped half way")

    monkeypatch.setattr(exporter.VideoWriter, "write", fail)
    with pytest.raises(RuntimeError):
        run(project, info, index, target)
    assert target.read_bytes() == b"an earlier export"
    monkeypatch.setattr(exporter.VideoWriter, "write", real)
    # Since 1.4D.1 the function replaces a file only if it is told that this was agreed to (it used to be its
    # default, which the classic window and the command line relied on without asking).
    run(project, info, index, target, replace=True)
    assert all(path.read_bytes() == b"mine" for path in mine)
    assert sorted(p.name for p in tmp_path.glob("out*")) == sorted([target.name, *(p.name for p in mine)])
    assert target.stat().st_size > 1000
    done = run(project, info, index, target)
    assert Path(done.path).name == "out (2).mp4", "and without that leave, the file that is there stays"


@pytest.mark.parametrize("lost", [1, 10**6])
def test_lost_sound_is_noticed(clip, make_project, tmp_path, monkeypatch, lost):
    project, info, index = make_project(clip)
    real, dropped = exporter._packets, []

    def fewer(container):
        counts = real(container)
        audio = next(s.index for s in container.streams if s.type == "audio")
        counts[audio] = max(0, counts[audio] - lost)
        dropped.append(audio)
        return counts

    monkeypatch.setattr(exporter, "_packets", fewer)
    with pytest.raises(MediaError, match="final check"):
        run(project, info, index, tmp_path / "out.mp4")
    assert dropped and not (tmp_path / "out.mp4").exists()


def test_variable_frame_rate_is_kept(tmp_path, make_project):
    gaps = np.array([1, 1, 3, 1, 2, 5, 1, 1, 4, 1] * 3)
    pts = (np.cumsum(gaps) * 512).tolist()
    src = synth.write_video(tmp_path / "vfr.mp4", synth.moving_camera(30, 240, 426), pts=pts,
                            time_base=Fraction(1, 15360))
    project, info, index = make_project(src)
    assert index.is_variable
    out = run(project, info, index, tmp_path / "out.mkv")
    _, new = probe(out.path)
    old_t, new_t = [[ix.time(i) for i in range(30)] for ix in (index, new)]
    assert np.allclose(old_t, new_t, atol=0.001)


@pytest.mark.parametrize("suffix", [".mkv", ".mov", ".webm"])
def test_containers(clip, make_project, tmp_path, suffix):
    source = clip
    if suffix == ".webm":
        source = synth.write_video(tmp_path / "s.webm", synth.moving_camera(20, 240, 426), codec="libvpx-vp9",
                                   options={"crf": "30", "b": "0", "cpu-used": "8"})
    project, info, index = make_project(source)
    out = run(project, info, index, tmp_path / f"out{suffix}")
    new, _ = probe(out.path)
    assert len(new.audio) == 1 and audio_packets(source)[5][0] == audio_packets(out.path)[5][0]


def test_rotation_aspect_and_colour_tags_are_kept(tmp_path, make_project):
    src = synth.write_video(tmp_path / "r.mp4", synth.moving_camera(12, 240, 426), rotation=90,
                            sar=Fraction(4, 3), color=(1, 1, 1, 1))
    project, info, index = make_project(src)
    assert info.rotation == 90 and info.sar == (4, 3) and info.display_size == (240, 568)
    new, _ = probe(run(project, info, index, tmp_path / "out.mp4").path)
    for name in ("rotation", "sar", "colorspace", "color_range", "color_primaries", "color_trc"):
        assert getattr(new, name) == getattr(info, name), name


def test_hdr10_stays_hdr10(tmp_path, make_project):
    params = ("log-level=error:hdr10=1:repeat-headers=1:max-cll=1000,400:"
              "master-display=G(13250,34500)B(7500,3000)R(34000,16000)WP(15635,16450)L(10000000,50)")
    src = synth.write_video(tmp_path / "hdr.mp4", synth.moving_camera(12, 240, 426), codec="libx265",
                            pix_fmt="yuv420p10le", options={"crf": "14", "x265-params": params}, color=(9, 16, 9, 1))
    project, info, index = make_project(src)
    assert info.hdr and info.bit_depth == 10
    out = run(project, info, index, tmp_path / "out.mp4")
    new, _ = probe(out.path)
    assert (new.bit_depth, new.color_trc, new.color_primaries, new.colorspace) == (10, 16, 9, 9)

    def side(path):
        with av.open(str(path)) as c:
            frame = next(c.decode(video=0))
            return {str(d.type): bytes(d) for d in frame.side_data
                    if any(k in str(d.type) for k in ("MASTERING", "CONTENT_LIGHT"))}

    assert side(src) and side(src) == side(out.path)


def test_subtitles_and_chapters_survive_and_can_be_dropped(clip, make_project, tmp_path):
    srt = tmp_path / "s.srt"
    srt.write_text("1\n00:00:00,100 --> 00:00:01,000\nHello\n", "utf-8")
    src = tmp_path / "subs.mkv"
    with av.open(str(clip)) as a, av.open(str(srt)) as b, av.open(str(src), "w") as out:
        streams = {s: out.add_stream_from_template(s) for s in (*a.streams, *b.streams)}
        out.set_chapters([{"id": 1, "start": 0, "end": 500, "time_base": Fraction(1, 1000),
                           "metadata": {"title": "Intro"}}])
        for container in (b, a):
            for p in container.demux():
                if p.dts is not None:
                    p.stream = streams[p.stream]
                    out.mux(p)
    project, info, index = make_project(src)
    assert len(info.subtitles) == 1 and info.chapters == 1
    kept, _ = probe(run(project, info, index, tmp_path / "kept.mkv").path)
    assert len(kept.subtitles) == 1 and kept.chapters == 1
    dropped, _ = probe(export(info, index, None, tmp_path / "dropped.mkv",
                              ExportSettings(keep_subtitles=False), quiet).path)
    assert not dropped.subtitles and len(dropped.audio) == 1
    # A text track that MP4 cannot hold is reported, not silently lost.
    result = run(project, info, index, tmp_path / "k.mp4")
    assert any("Subtitle" in n for n in result.notes)


def test_bad_inputs_are_explained(tmp_path, clip, make_project):
    junk = tmp_path / "junk.mp4"
    junk.write_bytes(b"not a video" * 1000)
    with pytest.raises(MediaError, match="could not open"):
        probe(junk)
    with pytest.raises(MediaError, match="no longer exists"):
        probe(tmp_path / "missing.mp4")
    sound = tmp_path / "sound.m4a"
    with av.open(str(clip)) as a, av.open(str(sound), "w", format="mp4") as out:
        s = out.add_stream_from_template(a.streams.audio[0])
        for p in a.demux(audio=0):
            if p.dts is not None:
                p.stream = s
                out.mux(p)
    with pytest.raises(MediaError, match="no video"):
        probe(sound)
    project, info, index = make_project(clip)
    with pytest.raises(CleanFrameError, match="replace your original"):
        export(info, index, None, clip, ExportSettings(), quiet)


def test_truncated_file_still_exports_what_it_has(tmp_path, clip, make_project):
    src = tmp_path / "whole.mkv"
    with av.open(str(clip)) as a, av.open(str(src), "w") as out:
        streams = {s: out.add_stream_from_template(s) for s in a.streams}
        for p in a.demux():
            if p.dts is not None:
                p.stream = streams[p.stream]
                out.mux(p)
    data = src.read_bytes()
    cut = tmp_path / "cut.mkv"
    cut.write_bytes(data[: int(len(data) * 0.6)])
    project, info, index = make_project(cut)
    assert 5 < len(index) < 50
    out = run(project, info, index, tmp_path / "out.mkv")
    assert out.frames >= len(index) - 2


def test_pixel_formats():
    assert planar_format("yuvj420p") == "yuv420p"
    assert planar_format("p010le") == "yuv420p10le"
    assert planar_format("nv12") == "yuv420p"
    assert planar_format("gbrp") == "yuv444p"
    assert planar_format("yuv444p12le") == "yuv444p12le"
    assert supports("libx264", "yuv420p") and not supports("libx264", "yuv444p12le")


@pytest.mark.parametrize("encoder_id, pix_fmt", [
    ("h264_amf", "yuv420p"), ("hevc_amf", "yuv420p"), ("hevc_amf", "yuv420p10le")])
def test_gpu_encoders(encoder_id, pix_fmt, tmp_path, make_project):
    if not supports(encoder_id, pix_fmt):
        pytest.skip("this computer has no AMD video encoder for this")
    codec = "ffv1" if "10" in pix_fmt else "libx264"
    src = synth.write_video(tmp_path / "s.mkv", synth.moving_camera(20, 360, 640), codec=codec, pix_fmt=pix_fmt,
                            options={} if codec == "ffv1" else {"crf": "8"}, audio=False)
    info, index = probe(src)
    out = export(info, index, None, tmp_path / "o.mp4", ExportSettings(encoder_id, "very_high"), quiet).path
    new, times = probe(out)
    assert new.bit_depth == info.bit_depth and len(times) == len(index)

    def samples(path):
        with av.open(str(path)) as c:
            return np.stack([planes(to_planar(f))[k][:360, :640].astype(np.float32)
                             for f in c.decode(video=0) for k in (0,)]), next(av.open(str(path)).decode(video=0))

    (a, first), (b, coded) = samples(src), samples(out)
    peak = 2**info.bit_depth - 1
    assert 10 * np.log10(peak**2 / ((a - b) ** 2).mean()) > 40
    for k in (1, 2):  # Swapped or shifted colour planes would show here.
        u, v = (planes(to_planar(f))[k].astype(np.float32) for f in (first, coded))
        assert 10 * np.log10(peak**2 / ((u - v) ** 2).mean()) > 36
