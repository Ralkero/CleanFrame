"""Writing the finished video, then checking it before calling it done."""

from __future__ import annotations

import errno
import logging
import os
import shutil
import tempfile
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

import av
import numpy as np

from ..errors import CleanFrameError, MediaError
from ..media import FrameIndex, FrameReader, MediaInfo, planar_format, probe
from ..media import cut as cutting
from ..media.color import planes, to_planar
from ..media.cut import Copied, Cut, Encoded
from ..media.probe import open_input
from ..media.writer import KEEP, VideoWriter, default_encoder, encoder, supports
from ..project import ExportSettings
from .composite import Compositor

log = logging.getLogger(__name__)
Report = Callable[[str, float], None]


@dataclass
class ExportResult:
    path: str
    encoder: str
    frames: int
    size: int
    notes: list[str] = field(default_factory=list)
    blend_seconds: float = 0.0
    encode_seconds: float = 0.0
    first: int = 0  # Frame of the source that the export begins with.
    sound: str = ""  # What happened to the sound, in words.
    checked: list[str] = field(default_factory=list)  # What the final check looked at.


@dataclass
class _Written:
    """What went into the file, for checking it."""

    frames: int = 0
    tracks: list[tuple[str, int, int, bool]] = field(default_factory=list)  # Kind, source, packets, encoded again.
    chapters: int = 0
    blending: float = 0.0
    encoding: float = 0.0
    notes: list[str] = field(default_factory=list)
    ends: list[np.ndarray] = field(default_factory=list)  # The first and the last picture, small.
    _before: tuple = (0, 0.0, 0.0)

    def tell(self, report: Report, stage: str, fraction: float) -> None:
        """With how long blending and encoding take for each frame, measured over the last few seconds."""
        n, blended, encoded = self._before
        spent = self.blending - blended + self.encoding - encoded
        if self.frames - n >= 8 and spent > 2 and (status := getattr(report, "status", None)):
            status(blending=(self.blending - blended) / (self.frames - n),
                   encoding=(self.encoding - encoded) / (self.frames - n))
            self._before = self.frames, self.blending, self.encoding
        report(stage, fraction)


def estimate_size(info: MediaInfo, frames: int, quality: str, share: float = 1.0) -> int:
    """A rough guess in bytes, for the disk check and the export dialog. ``share``: how much of the video it is."""
    if quality == KEEP:
        return int(info.size_bytes * share)
    if quality == "lossless":
        return int(info.width * info.height * 1.5 * (2 if info.bit_depth > 8 else 1) * frames * 0.45)
    factor = {"smaller": 1.0, "high": 1.6, "very_high": 3.0}[quality]
    return int(info.size_bytes * factor * share)


def export(info: MediaInfo, index: FrameIndex, compositor: Compositor | None, target: Path,
           settings: ExportSettings, report: Report, span: tuple[int, int] | None = None, *,
           replace: bool = True, began: Callable[[Path], None] = lambda _path: None) -> ExportResult:
    """Encode the video with results blended in. The target appears only once it has been checked.

    ``compositor`` may be None to only drop subtitle tracks. ``span`` exports the frames ``[start, stop)`` alone; see
    media/cut.py for what happens to the sound then. Otherwise every other track is copied unchanged. Without
    ``replace``, a file that already has the name is kept, and the new one gets a number. ``began`` hears the name of
    the unfinished file, which only a crash leaves behind.
    """
    target = Path(target).resolve()
    if _same_file(target, Path(info.path)):
        raise CleanFrameError("The export would replace your original video.", "Choose a different name or folder.")
    start, stop = span or (0, len(index))
    if not 0 <= start < stop <= len(index):
        raise CleanFrameError("The range to export is empty or lies outside the video.", "Choose it again.")
    span = None if (start, stop) == (0, len(index)) else (start, stop)
    target.parent.mkdir(parents=True, exist_ok=True)
    encoder_id = settings.encoder
    if encoder_id == KEEP:
        if compositor or span:
            raise CleanFrameError("The pictures can only be kept as they are if nothing is removed from them and the "
                                  "whole video is exported.", "Choose a video codec.")
    else:
        pix_fmt = planar_format(info.pix_fmt)
        enc = encoder(encoder_id) if encoder_id else default_encoder(info, pix_fmt, target.suffix.lower())
        encoder_id = enc.id
        if not supports(enc.id, pix_fmt, (info.width, info.height)):
            raise MediaError(
                f"{enc.label} cannot write this video's {info.bit_depth}-bit format on this computer.",
                "Choose another codec. CleanFrame will not reduce the colour depth without asking.")
    need = estimate_size(info, stop - start, KEEP if encoder_id == KEEP else settings.quality,
                         (stop - start) / len(index))
    free = shutil.disk_usage(target.parent).free
    if free < need:
        raise CleanFrameError(f"There may not be enough disk space: about {need / 1e9:.1f} GB is needed and "
                              f"{free / 1e9:.1f} GB is free.", "Free some space or export to another drive.")

    if compositor and (gap := compositor.first_gap(start, stop)) is not None:
        raise CleanFrameError(f"Frame {gap + 1} has not been repaired yet, so the export was not started.",
                              "Export again to make the missing part. Everything finished so far is kept.")
    # A new, random name, so that no existing file can be in the way or be mistaken for ours.
    handle, name = tempfile.mkstemp(suffix=target.suffix, prefix=f"{target.stem[:60]}.exporting-", dir=target.parent)
    os.close(handle)
    partial = Path(name)
    began(partial)
    if os.name == "posix":  # Temporary files are private; an export should be like any other new file.
        mask = os.umask(0)
        os.umask(mask)
        partial.chmod(0o666 & ~mask)
    try:
        cut = cutting.make_cut(info, index, start, stop, target.suffix.lower()) if span else None
        if encoder_id == KEEP:
            wrote = _copy_all(info, index, partial, settings, report)
        elif cut:
            wrote = _encode_part(info, index, cut, compositor, partial, encoder_id, settings, report)
        else:
            wrote = _encode(info, index, compositor, partial, encoder_id, settings, report)
        report("Checking the result", 0.0)
        checked = _validate(partial, info, index, wrote, cut, encoder_id == KEEP, report)
        placed = _publish(partial, target, replace)
        if placed != target:
            wrote.notes.append(f"There already was a file named “{target.name}”, so this one is called "
                               f"“{placed.name}”.")
            target = placed
    except OSError as exc:
        if exc.errno == errno.ENOSPC:
            raise CleanFrameError("The disk is full, so the export was stopped.",
                                  "Free some space or choose another drive. Finished AI work has been kept.") from exc
        raise
    finally:
        partial.unlink(missing_ok=True)
    report("Checking the result", 1.0)
    return ExportResult(str(target), encoder_id, wrote.frames, target.stat().st_size, wrote.notes,
                        round(wrote.blending, 2), round(wrote.encoding, 2), start, _said(info, cut), checked)


def _publish(partial: Path, target: Path, replace: bool) -> Path:
    """Give a finished file its name. If something else has that name by now, and replacing it was not agreed to, the
    new file gets a number. Returns where it is."""
    if replace:
        os.replace(partial, target)
        return target
    n = 1
    out = target
    while n < 10000:
        try:
            if os.name == "nt":
                os.rename(partial, out)  # Fails if the name is taken.
            else:
                try:
                    os.link(partial, out)
                    partial.unlink()
                except PermissionError:  # A file system without links.
                    if out.exists():
                        raise FileExistsError from None
                    os.rename(partial, out)
            return out
        except FileExistsError:
            n += 1
            out = target.with_name(f"{target.stem} ({n}){target.suffix}")
    raise CleanFrameError("No free name was found for the exported file.", "Choose another folder.")


def _said(info: MediaInfo, cut: Cut | None) -> str:
    if not info.audio:
        return ""
    if cut is None:
        return "The sound was copied unchanged."
    kinds = {s.text() for s in cut.sounds if s.how != "drop"}
    return f"The sound was {' or '.join(sorted(kinds))}." if kinds else ""


def _same_file(a: Path, b: Path) -> bool:
    """Also true for another spelling of the path, a link, or a second name for the same file."""
    try:
        return a == b or os.path.samefile(a, b)
    except OSError:
        return False


def _small(frame: av.VideoFrame) -> np.ndarray:
    """The brightness of a picture in 32 by 18 fields, from 0 to 1."""
    y = planes(to_planar(frame))[0]
    top = 255 if y.dtype == np.uint8 else 1023 if "10" in frame.format.name or frame.format.name == "p010le" else 4095
    rows, columns = (np.linspace(0, n, k + 1).astype(int) for n, k in zip(y.shape, (18, 32), strict=True))
    step = max(1, y.shape[0] // 540)
    return np.array([[y[a:max(b, a + 1):step, c:max(d, c + 1):step].mean() for c, d in zip(columns, columns[1:],
                    strict=False)] for a, b in zip(rows, rows[1:], strict=False)], np.float32) / top


class _Pictures:
    """Blends the results in and hands the pictures to the writer."""

    def __init__(self, compositor: Compositor | None, wrote: _Written, first: int, last: int, shift: int = 0) -> None:
        self.compositor, self.wrote, self.first, self.last, self.shift = compositor, wrote, first, last, shift

    def ready(self, frame: av.VideoFrame, i: int, index: FrameIndex) -> av.VideoFrame:
        began = time.perf_counter()
        done = self.compositor.apply(frame, i).frame if self.compositor else to_planar(frame)
        if i in (self.first, self.last):
            self.wrote.ends.append(_small(done))
        done.time_base = index.time_base
        if self.shift:
            done.pts -= self.shift
        self.wrote.blending += time.perf_counter() - began
        return done

    def write(self, writer: VideoWriter, frame: av.VideoFrame) -> None:
        began = time.perf_counter()
        writer.write(frame)
        self.wrote.encoding += time.perf_counter() - began
        self.wrote.frames += 1


def _encode(info: MediaInfo, index: FrameIndex, compositor: Compositor | None, partial: Path, encoder_id: str,
            settings: ExportSettings, report: Report) -> _Written:
    """The whole video in one pass over the file."""
    writer: VideoWriter | None = None
    waiting: list[av.Packet] = []
    copied: Counter = Counter()
    damaged, wrote, ok = 0, _Written(), False
    pictures = _Pictures(compositor, wrote, 0, len(index) - 1)
    with open_input(info.path) as source:
        video = source.streams[info.video_stream]
        video.thread_type = "AUTO"
        wanted = {t.index for t in [*info.audio, *(info.subtitles if settings.keep_subtitles else [])]}
        streams = [video] + [s for s in source.streams if s.index in wanted]
        try:
            for packet in source.demux(streams):
                # The packet that marks the end always has stream_index 0, whichever track it belongs to. Asking its
                # stream instead keeps the last pictures of videos whose sound comes first.
                if packet.stream.index != video.index:
                    if packet.size == 0:
                        continue
                    if writer is None:
                        waiting.append(packet)
                    else:
                        copied[packet.stream_index] += writer.copy(packet)
                    continue
                try:
                    frames = packet.decode()
                except av.error.InvalidDataError:
                    damaged += 1
                    continue
                for frame in frames:
                    i = index.lookup(frame.pts) if frame.pts is not None else None
                    if i is None:
                        continue
                    done = pictures.ready(frame, i, index)
                    if writer is None:
                        writer = VideoWriter(partial, source, info, done, encoder_id, settings.quality,
                                             keep_subtitles=settings.keep_subtitles)
                        for p in waiting:
                            copied[p.stream_index] += writer.copy(p)
                        waiting.clear()
                    pictures.write(writer, done)
                    if wrote.frames % 4 == 0:
                        wrote.tell(report, "Exporting", min(1.0, wrote.frames / len(index)))
            if writer is None:
                raise MediaError("No frames could be read from the video.", "The file may be damaged.")
            ok = True
        finally:
            if writer is not None:
                writer.close(flush=ok)
    wrote.tracks = [(kind, n, copied[n], False) for kind, n in writer.order]
    wrote.chapters = writer.chapters
    wrote.notes = writer.notes
    if damaged:
        wrote.notes.append(f"{damaged} damaged part(s) of the video could not be read and were skipped.")
    return wrote


def _encode_part(info: MediaInfo, index: FrameIndex, cut: Cut, compositor: Compositor | None, partial: Path,
                 encoder_id: str, settings: ExportSettings, report: Report) -> _Written:
    """A range. Pictures and other tracks are read separately, since each has to begin somewhere else in the file."""
    writer: VideoWriter | None = None
    copied: Counter = Counter()
    wrote, ok = _Written(), False
    pictures = _Pictures(compositor, wrote, cut.start, cut.stop - 1, cut.first_pts)
    others: Copied | None = None
    sounds: dict[int, Encoded] = {}

    def fill(seconds: float) -> None:
        """Everything besides the pictures up to this moment. Players want all of it close together."""
        for packet in others.until(seconds):
            copied[packet.stream_index] += writer.copy(packet)
        for sound in sounds.values():
            for packet in sound.until(seconds):
                writer.write_sound(packet)

    with open_input(info.path) as source, FrameReader(info, index) as reader:
        try:
            for i, frame in reader.frames(cut.start, cut.stop):
                done = pictures.ready(frame, i, index)
                if writer is None:
                    writer = VideoWriter(partial, source, info, done, encoder_id, settings.quality,
                                         keep_subtitles=settings.keep_subtitles, cut=cut)
                    kinds = dict((n, kind) for kind, n in writer.order)
                    others = Copied(info, cut, {n: kinds[n] for n in writer.copied})
                    for plan in cut.sounds:
                        if plan.track.index in writer.encoded:
                            sounds[plan.track.index] = Encoded(info, index, cut, plan,
                                                               writer.encoded[plan.track.index])
                pictures.write(writer, done)
                fill(index.time(i) - index.time(cut.start) + 0.1)
                if wrote.frames % 4 == 0:
                    wrote.tell(report, "Exporting", min(1.0, wrote.frames / (cut.stop - cut.start)))
            if writer is None:
                raise MediaError("No frames could be read from this part of the video.", "The file may be damaged.")
            fill(float("inf"))
            ok = True
        finally:
            for thing in (*sounds.values(), *([others] if others else [])):
                thing.close()
            if writer is not None:
                writer.close(flush=ok)
    wrote.tracks = [(kind, n, sounds[n].written if n in sounds else copied[n], n in sounds)
                    for kind, n in writer.order]
    wrote.chapters = writer.chapters
    wrote.notes = [*writer.notes, *others.notes]
    if wrote.frames != cut.stop - cut.start:
        wrote.notes.append(f"{cut.stop - cut.start - wrote.frames} frames of this part are damaged and were skipped.")
    return wrote


def _copy_all(info: MediaInfo, index: FrameIndex, partial: Path, settings: ExportSettings,
              report: Report) -> _Written:
    """Pictures and sound exactly as they are, in a new file. For leaving out subtitle tracks."""
    copied: Counter = Counter()
    wrote, ok = _Written(), False
    early: list[av.Packet] = []
    step = max(1, int(np.median(np.diff(index.pts)))) if len(index) > 1 else 1
    with open_input(info.path) as source:
        video = source.streams[info.video_stream]
        writer = VideoWriter(partial, source, info, None, KEEP, "", keep_subtitles=settings.keep_subtitles)
        try:
            for packet in source.demux([video, *(source.streams[n] for n in writer.copied)]):
                if packet.size == 0:
                    continue
                if packet.stream_index == video.index:
                    wrote.frames += packet.pts is not None and not packet.is_discard
                    # Pictures are stored in another order than they are shown, and some files only say when each is
                    # shown. The first ones then have no place in the order until one that has it is known.
                    early.append(packet)
                    if packet.dts is None and len(early) < 40:
                        continue
                    if packet.dts is None:
                        raise MediaError("This file does not say in which order its pictures are stored, so they "
                                         "cannot be copied as they are.", "Choose a video codec instead.")
                    for back, waiting in enumerate(reversed(early)):
                        if waiting.dts is None:
                            waiting.dts = packet.dts - back * step
                    for ready in early:
                        writer.copy_picture(ready)
                    early.clear()
                    if wrote.frames % 200 == 0:
                        report("Copying", min(1.0, wrote.frames / len(index)))
                else:
                    copied[packet.stream_index] += writer.copy(packet)
            ok = True
        finally:
            writer.close(flush=ok)
    wrote.tracks = [(kind, n, copied[n], False) for kind, n in writer.order]
    wrote.chapters, wrote.notes = writer.chapters, writer.notes
    return wrote


def _packets(container: av.container.InputContainer) -> Counter:
    counts: Counter = Counter()
    for packet in container.demux():
        if packet.size:
            counts[packet.stream_index] += 1
    return counts


PROBLEM = "The exported file did not pass its final check, so it was discarded."


def _validate(partial: Path, info: MediaInfo, index: FrameIndex, wrote: _Written, cut: Cut | None, kept: bool,
              report: Report) -> list[str]:
    """Read the new file and compare it with what should be in it. Raises if anything is off. Returns what was
    looked at."""
    start, stop = (cut.start, cut.stop) if cut else (0, len(index))
    made, new = probe(partial)
    checked = [f"{wrote.frames:,} frames"]
    if len(new) != wrote.frames:
        raise MediaError(PROBLEM, f"Expected {wrote.frames} frames and found {len(new)}.")
    tolerance = float(max(index.time_base, new.time_base, Fraction(1, 1000))) * 1.01
    if wrote.frames == stop - start:
        old = index.pts[start:stop]
        drift = float(np.abs((old - old[0]) * float(index.time_base)
                             - (new.pts - new.pts[0]) * float(new.time_base)).max())
        if drift > tolerance:
            raise MediaError(PROBLEM, f"Frame timing moved by {drift * 1000:.1f} ms.")
        checked.append("their timing")
    elif not cut:
        wrote.notes.append(f"The source has {len(index)} frames but only {wrote.frames} could be decoded.")
    if (made.width, made.height, made.rotation) != (info.width, info.height, info.rotation) or \
            abs(made.sar[0] * info.sar[1] / max(1, made.sar[1] * info.sar[0]) - 1) > 0.01:
        raise MediaError(PROBLEM, f"The picture is {made.width} × {made.height}, turned by {made.rotation}°.")
    if not kept:
        _check_pictures(made, new, wrote)
        checked.append("the first and the last picture")
    _check_tracks(partial, wrote)
    if wrote.tracks:
        checked.append(f"{len(wrote.tracks)} other tracks" if len(wrote.tracks) > 1 else "the other track")
    if made.chapters != wrote.chapters:
        raise MediaError(PROBLEM, f"There should be {wrote.chapters} chapters and there are {made.chapters}.")
    report("Checking the result", 0.6)
    if cut:
        _check_times(partial, made, new, info, index, wrote, cut)
        checked.append("sound and subtitles against the source")
    log.info("Validated export: %d frames, other tracks %s", wrote.frames, wrote.tracks)
    return checked


def _check_pictures(made: MediaInfo, new: FrameIndex, wrote: _Written) -> None:
    """The first and last picture are those that were meant. Encoding changes them a little."""
    with FrameReader(made, new) as reader:
        for name, wanted, i in zip(("first", "last"), (wrote.ends[0], wrote.ends[-1]), (0, len(new) - 1),
                                   strict=True):
            off = float(np.abs(_small(reader.frame(i)) - wanted).mean())
            if off > 0.03:
                raise MediaError(PROBLEM, f"The {name} picture is not the right one (difference {off:.1%}).")


def _check_tracks(partial: Path, wrote: _Written) -> None:
    with open_input(partial) as out:
        counts = _packets(out)
        streams = [(s.index, s.type) for s in out.streams]
    # The other tracks come after the video, in the order they were added.
    for kind, what in (("audio", "sound"), ("subtitle", "subtitles")):
        wanted = [n for k, _, n, _ in wrote.tracks if k == kind]
        found = [counts[i] for i, k in streams if k == kind]
        # MP4 fills silences between subtitles with empty ones, so there may be more of those.
        enough = found == wanted if kind == "audio" else (
            len(found) == len(wanted) and all(f >= w for f, w in zip(found, wanted, strict=True)))
        if not enough:
            raise MediaError(PROBLEM, f"The {what} should have {wanted or 'no'} packets per track and has "
                                      f"{found or 'none'}.")


def _check_times(partial: Path, made: MediaInfo, new: FrameIndex, info: MediaInfo, index: FrameIndex, wrote: _Written,
                 cut: Cut) -> None:
    """For a range: the sound fits the source to a few milliseconds, and nothing reaches out of it."""
    length, start = new.duration, index.time(cut.start)
    if abs(length - cut.seconds) > 0.05 + float(new.time_base):
        raise MediaError(PROBLEM, f"It should last {cut.seconds:.3f} s and lasts {length:.3f} s.")
    for (kind, source, _, _), track in zip([t for t in wrote.tracks if t[0] == "audio"], made.audio, strict=True):
        assert kind == "audio"
        off = cutting.apart((info, index, source), (made, new, track.index), start, min(length, cut.seconds))
        if off and max(map(abs, off)) > 0.012:
            raise MediaError(PROBLEM, f"The sound is {max(off, key=abs) * 1000:+.0f} ms away from the pictures.")
        if not off and not cutting.silent(info, index, source, start, cut.seconds) and \
                cutting.silent(made, new, track.index, 0.0, length):
            raise MediaError(PROBLEM, "A sound track is silent that should not be.")
    texts = {t.index: t.codec for t in made.subtitles}
    with open_input(partial) as out:
        origin = float(int(new.pts[0]) * new.time_base)
        for packet in out.demux([out.streams[n] for n in (*texts, *(t.index for t in made.audio))]):
            if not packet.size or packet.pts is None:
                continue
            begin = float(packet.pts * packet.time_base) - origin
            words = packet.stream_index in texts
            if words and not cutting.shown(packet, texts[packet.stream_index]):
                continue
            end = begin + float((packet.duration or 0) * packet.time_base)
            if begin > length + 0.002 or (words and (begin < -0.002 or end > length + 0.01)) or end > length + 0.15:
                what = "A subtitle" if words else "Sound"
                raise MediaError(PROBLEM, f"{what} from {begin:.3f} to {end:.3f} s lies outside the range.")
