"""Writing the finished video, then checking it before calling it done.

Which frames of the source went into the file is written down while they are written, and the finished file is compared
with that: see integrity.py for the strict and the recovering way.
"""

from __future__ import annotations

import errno
import logging
import os
import shutil
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

import av
import numpy as np

from .. import guard
from ..errors import CleanFrameError, MediaError
from ..media import FrameIndex, FrameReader, MediaInfo, planar_format, probe
from ..media import cut as cutting
from ..media.color import planes, to_planar
from ..media.cut import Copied, Cut, Encoded
from ..media.probe import open_input
from ..media.writer import KEEP, VideoWriter, default_encoder, encoder, supports
from ..project import ExportSettings
from . import integrity
from .composite import Compositor
from .integrity import FAILED, NOT_APPLICABLE, PASSED, RECOVER, STRICT, Frames, IntegrityError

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
    integrity: dict = field(default_factory=dict)  # See ``integrity.Frames.report``.


@dataclass
class _Written:
    """What went into the file, for checking it."""

    frames: int = 0
    tracks: list[tuple[str, int, int, bool]] = field(default_factory=list)  # Kind, source, packets, encoded again.
    chapters: int = 0
    blending: float = 0.0
    encoding: float = 0.0
    notes: list[str] = field(default_factory=list)
    samples: dict[int, np.ndarray] = field(default_factory=dict)  # Some pictures, small, by their place in the file.
    map: Frames | None = None  # Which frames of the source they are.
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
           replace: bool = True, began: Callable[[Path], None] = lambda _path: None,
           recover: bool = False) -> ExportResult:
    """Encode the video with results blended in. The target appears only once it has been checked.

    Every frame has to be there, or nothing is saved. With ``recover``, frames that cannot be read are left out and
    listed in the result's ``integrity``.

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
    kept = False  # The unfinished file stays, because it is the only copy of a finished video.
    began(partial)
    if os.name == "posix":  # Temporary files are private; an export should be like any other new file.
        mask = os.umask(0)
        os.umask(mask)
        partial.chmod(0o666 & ~mask)
    try:
        cut = cutting.make_cut(info, index, start, stop, target.suffix.lower()) if span else None
        wrote = _Written(map=Frames(start, stop, RECOVER if recover else STRICT))
        try:
            if encoder_id == KEEP:
                _copy_all(info, index, partial, settings, report, wrote)
            elif cut:
                _encode_part(info, index, cut, compositor, partial, encoder_id, settings, report, wrote)
            else:
                _encode(info, index, compositor, partial, encoder_id, settings, report, wrote)
        except IntegrityError:
            raise
        except MediaError as exc:  # The decoder gave up on a piece of the file.
            if recover:
                raise
            raise IntegrityError(str(exc), "Nothing was saved, and an existing file was not touched. Finished AI work "
                                 "has been kept. You can export again and let CleanFrame leave out what it cannot "
                                 "read.", wrote.map.report(known=wrote.map.missing(wrote.map.read_to()),
                                                           recoverable=True)) from exc
        report("Checking the result", 0.0)
        checked, verdict = _validate(partial, info, index, wrote, cut, encoder_id == KEEP, report)
        wrote.notes += integrity.summary(verdict)
        try:
            placed = _publish(partial, target, replace)
        except OSError as exc:
            # The video is whole and checked; only its name could not be given. Deleting it now would throw away the
            # work for nothing, so it stays where it is, and the message says where.
            kept = partial.is_file()
            error = CleanFrameError(
                f"The video is finished, but it could not be saved as “{target.name}”: {exc.strerror or exc}.",
                (f"It was kept in the same folder as “{partial.name}”. Give that file the name you want, or export "
                 "again." if kept else "Export again, or choose another folder."))
            error.details = {"kept": str(partial) if kept else "", "target": str(target)}
            raise error from exc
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
        if not kept:
            _discard(partial)
    report("Checking the result", 1.0)
    return ExportResult(str(target), encoder_id, wrote.frames, target.stat().st_size, wrote.notes,
                        round(wrote.blending, 2), round(wrote.encoding, 2), start, _said(info, cut), checked, verdict)


def _discard(partial: Path) -> None:
    """Remove the unfinished file. If that fails, the export is not wrong because of it."""
    try:
        partial.unlink(missing_ok=True)
    except OSError:
        log.warning("The unfinished file %s could not be removed", partial, exc_info=True)


def _publish(partial: Path, target: Path, replace: bool) -> Path:
    """Give a finished file its name. If something else has that name by now, and replacing it was not agreed to, the
    new file gets a number. Returns where it is.

    Without ``replace`` the name is taken in one step that fails if the name exists, so a file that appears at any
    moment, from this or another program, is never written over. Looking first and renaming afterwards would not do.
    An error leaves ``partial`` where it is, with everything in it."""
    if replace:
        os.replace(partial, target)
        return target
    n = 1
    out = target
    while n < 10000:
        try:
            _place(partial, out)
            return out
        except FileExistsError:
            n += 1
            out = target.with_name(f"{target.stem} ({n}){target.suffix}")
    raise CleanFrameError("No free name was found for the exported file.", "Choose another folder.")


def _place(partial: Path, out: Path) -> None:
    """Move ``partial`` to the name ``out``, or raise FileExistsError if there is something with that name."""
    if os.name == "nt":
        os.rename(partial, out)  # Windows refuses to rename onto an existing name, as one step.
        return
    if _rename_new(partial, out):
        return
    try:
        _link(partial, out)  # A second name for the same file: fails if the name is taken, as one step.
    except FileExistsError:
        raise
    except OSError:  # A file system without such links (FAT, some network and phone storage), or not allowed.
        _reserve_and_move(partial, out)
        return
    # It is published. The first name is only left over now, and failing to remove it is not a failed export.
    _discard(partial)


def _link(partial: Path, out: Path) -> None:
    os.link(partial, out)


def _rename_new(partial: Path, out: Path) -> bool:
    """Linux: rename that fails if the new name exists (renameat2 with RENAME_NOREPLACE). False if this system or
    this file system cannot do it; then nothing has happened."""
    if not sys.platform.startswith("linux"):
        return False
    try:
        import ctypes

        rename = ctypes.CDLL(None, use_errno=True).renameat2
    except (OSError, AttributeError, ImportError):
        return False
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    guard.check(out)  # Python does not see this call.
    at_cwd, no_replace = -100, 1
    if rename(at_cwd, os.fsencode(partial), at_cwd, os.fsencode(out), no_replace) == 0:
        return True
    number = ctypes.get_errno()
    if number == errno.EEXIST:
        raise FileExistsError(number, os.strerror(number), str(out))
    if number in (errno.EINVAL, errno.ENOSYS, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EPERM):
        return False  # Not on this file system. The next way is tried.
    raise OSError(number, os.strerror(number), str(out))


def _reserve_and_move(partial: Path, out: Path) -> None:
    """Without links: take the name with an empty file, which fails if it exists, then move the video onto that empty
    file. Another program that plays by no rules could still swap the empty file for its own in between; that it is
    still ours is looked at right before, which makes that moment as short as it can be made."""
    handle = os.open(out, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666)
    try:
        mine = os.fstat(handle)
    finally:
        os.close(handle)

    def ours() -> bool:
        try:
            now = os.lstat(out)
        except OSError:
            return False
        return (now.st_dev, now.st_ino, now.st_size) == (mine.st_dev, mine.st_ino, 0)

    try:
        if not ours():
            raise FileExistsError(errno.EEXIST, "The name was taken by something else", str(out))
        os.rename(partial, out)
    except FileExistsError:
        raise
    except BaseException:
        if ours():  # Only ever the empty file made here.
            _discard(out)
        raise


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

    def __init__(self, compositor: Compositor | None, wrote: _Written, shift: int = 0) -> None:
        self.compositor, self.wrote, self.shift = compositor, wrote, shift
        self.looked = _sample_places(wrote.map.expected)

    def wanted(self, i: int) -> bool:
        """Whether the frame that the decoder hands over belongs into the file. May end a strict export."""
        return self.wrote.map.take(i)

    def ready(self, frame: av.VideoFrame, i: int, index: FrameIndex) -> av.VideoFrame:
        began = time.perf_counter()
        done = self.compositor.apply(frame, i).frame if self.compositor else to_planar(frame)
        place = len(self.wrote.map.written) - 1
        if place in self.looked:
            self.wrote.samples[place] = _small(done)
        elif self.wrote.map.mode == RECOVER:  # Which one is the last is not known before the end.
            self.wrote.samples[-1] = _small(done)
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


def _decoded(packet: av.Packet) -> list[av.VideoFrame]:
    """The pictures in a piece of the file. Here, so that tests can lose, repeat or swap some."""
    return packet.decode()


def _sample_places(n: int) -> set[int]:
    """Which pictures of a file with ``n`` frames are compared with what was meant: both ends and six between."""
    return {round(k * (n - 1) / 7) for k in range(8)} if n > 1 else {0}


def _encode(info: MediaInfo, index: FrameIndex, compositor: Compositor | None, partial: Path, encoder_id: str,
            settings: ExportSettings, report: Report, wrote: _Written) -> None:
    """The whole video in one pass over the file."""
    writer: VideoWriter | None = None
    waiting: list[av.Packet] = []
    copied: Counter = Counter()
    ok = False
    pictures = _Pictures(compositor, wrote)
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
                    frames = _decoded(packet)
                except av.error.InvalidDataError as exc:
                    wrote.map.damaged += 1
                    if wrote.map.mode == STRICT:
                        at = index.lookup(packet.pts) if packet.pts is not None else None
                        raise IntegrityError(
                            "The video is damaged: a part of it" + (f", around frame {at + 1}," if at is not None
                                                                    else "") + " could not be decoded.",
                            "Nothing was saved, and an existing file was not touched. Finished AI work has been kept. "
                            "You can export again and let CleanFrame leave out what it cannot read.",
                            wrote.map.report(known=wrote.map.missing(wrote.map.read_to()),
                                             recoverable=True)) from exc
                    continue
                for frame in frames:
                    i = index.lookup(frame.pts) if frame.pts is not None else None
                    if i is None:
                        wrote.map.strangers += 1
                        continue
                    if not pictures.wanted(i):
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
            wrote.map.end()
            ok = True
        finally:
            if writer is not None:
                writer.close(flush=ok)
    wrote.tracks = [(kind, n, copied[n], False) for kind, n in writer.order]
    wrote.chapters = writer.chapters
    wrote.notes = writer.notes


def _encode_part(info: MediaInfo, index: FrameIndex, cut: Cut, compositor: Compositor | None, partial: Path,
                 encoder_id: str, settings: ExportSettings, report: Report, wrote: _Written) -> None:
    """A range. Pictures and other tracks are read separately, since each has to begin somewhere else in the file."""
    writer: VideoWriter | None = None
    copied: Counter = Counter()
    ok = False
    pictures = _Pictures(compositor, wrote, cut.first_pts)
    others: Copied | None = None
    sounds: dict[int, Encoded] = {}

    def fill(seconds: float) -> None:
        """Everything besides the pictures up to this moment. Players want all of it close together."""
        for packet in others.until(seconds):
            copied[packet.stream_index] += writer.copy(packet)
        for sound in sounds.values():
            for packet in sound.until(seconds):
                writer.write_sound(packet)

    with open_input(info.path) as source, \
            FrameReader(info, index, tolerant=wrote.map.mode == RECOVER) as reader:
        try:
            for i, frame in reader.frames(cut.start, cut.stop):
                if not pictures.wanted(i):
                    continue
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
            wrote.map.damaged += reader.damaged
            if writer is None:
                raise MediaError("No frames could be read from this part of the video.", "The file may be damaged.")
            wrote.map.end()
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


def _copy_all(info: MediaInfo, index: FrameIndex, partial: Path, settings: ExportSettings,
              report: Report, wrote: _Written) -> None:
    """Pictures and sound exactly as they are, in a new file. For leaving out subtitle tracks."""
    copied: Counter = Counter()
    ok = False
    shown: list[int] = []  # Pictures are stored in another order than they are shown.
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
                    if packet.pts is not None and not packet.is_discard:
                        wrote.frames += 1
                        if (i := index.lookup(packet.pts)) is None:
                            wrote.map.strangers += 1
                        else:
                            shown.append(i)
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
            for i in sorted(shown):
                wrote.map.take(i)
            wrote.map.end()
            ok = True
        finally:
            writer.close(flush=ok)
    wrote.tracks = [(kind, n, copied[n], False) for kind, n in writer.order]
    wrote.chapters, wrote.notes = writer.chapters, writer.notes


def _packets(container: av.container.InputContainer) -> Counter:
    counts: Counter = Counter()
    for packet in container.demux():
        if packet.size:
            counts[packet.stream_index] += 1
    return counts


PROBLEM = "The exported file did not pass its final check, so it was discarded."


def _validate(partial: Path, info: MediaInfo, index: FrameIndex, wrote: _Written, cut: Cut | None, kept: bool,
              report: Report) -> tuple[list[str], dict]:
    """Read the new file and compare it with what should be in it. Raises if anything is off. Returns what was
    looked at, in words and as a report with a state for each check."""
    frames, checks = wrote.map, {}
    made, new = probe(partial)
    source = np.asarray(frames.written, np.int64)

    def fail(check: str, detail: str) -> IntegrityError:
        checks[check] = FAILED
        return IntegrityError(PROBLEM, detail, frames.report(checks))

    # Every frame that was handed to the encoder is in the file, and in strict mode those are all that were asked for.
    if len(new) != len(source):
        raise fail("frames", f"{len(source)} frames were written and the file has {len(new)}.")
    if frames.mode == STRICT and not frames.complete():
        raise fail("frames", f"It should have {frames.expected} frames and has {len(source)}: "
                             f"{integrity.words(frames.missing())} of the source are missing.")
    checks["frames"] = PASSED
    checked = [f"{len(source):,} frames"]
    if len(new) > 1 and not (np.diff(new.pts) > 0).all():
        raise fail("order", "Two frames of the file have the same time, or are in the wrong order.")
    checks["order"] = PASSED
    # Each frame is as far from the first one as it is in the source, whichever frames are missing between them.
    tolerance = float(max(index.time_base, new.time_base, Fraction(1, 1000))) * 1.01
    old = index.pts[source]
    drift = np.abs((old - old[0]) * float(index.time_base) - (new.pts - new.pts[0]) * float(new.time_base))
    if float(drift.max()) > tolerance:
        worst = int(drift.argmax())
        raise fail("timing", f"Frame {int(source[worst]) + 1} moved by {float(drift.max()) * 1000:.1f} ms.")
    checks["timing"] = PASSED
    checked.append("their timing")
    head = float(int(old[0] - index.pts[frames.start]) * index.time_base)  # Seconds missing at the beginning.
    if (made.width, made.height, made.rotation) != (info.width, info.height, info.rotation) or \
            abs(made.sar[0] * info.sar[1] / max(1, made.sar[1] * info.sar[0]) - 1) > 0.01:
        raise fail("size", f"The picture is {made.width} × {made.height}, turned by {made.rotation}°.")
    checks["size"] = PASSED
    if kept:
        checks["pictures"] = NOT_APPLICABLE  # They were copied as they are, not made.
    else:
        try:
            looked = _check_pictures(made, new, wrote)
        except MediaError as exc:
            raise fail("pictures", exc.hint) from exc
        checks["pictures"] = PASSED
        checked.append(f"{looked} of its pictures")
    try:
        _check_tracks(partial, wrote)
    except MediaError as exc:
        raise fail("subtitles" if "subtitles" in exc.hint else "sound", exc.hint) from exc
    kinds = {kind for kind, *_ in wrote.tracks}
    # For a whole video, sound and subtitles are copied piece by piece, and the pieces were counted. For a part, they
    # are also compared with the source below.
    checks["sound"] = PASSED if "audio" in kinds else NOT_APPLICABLE
    checks["subtitles"] = PASSED if "subtitle" in kinds else NOT_APPLICABLE
    if wrote.tracks:
        checked.append(f"{len(wrote.tracks)} other tracks" if len(wrote.tracks) > 1 else "the other track")
    if made.chapters != wrote.chapters:
        raise fail("chapters", f"There should be {wrote.chapters} chapters and there are {made.chapters}.")
    checks["chapters"] = PASSED if wrote.chapters else NOT_APPLICABLE
    report("Checking the result", 0.6)
    if cut:
        try:
            _check_times(partial, made, new, info, index, wrote, cut, head)
        except MediaError as exc:
            raise fail("subtitles" if "subtitle" in exc.hint else "sound", exc.hint) from exc
        checked.append("sound and subtitles against the source")
    log.info("Validated export: %d of %d frames, other tracks %s", len(source), frames.expected, wrote.tracks)
    return checked, frames.report(checks, timing_ms=round(float(drift.max()) * 1000, 3),
                                  shift_ms=round(head * 1000, 3), pictures_compared=len(wrote.samples) if not kept
                                  else 0, sound_compared="with the source" if cut and "audio" in kinds else
                                  "by counting its pieces" if "audio" in kinds else "")


def _check_pictures(made: MediaInfo, new: FrameIndex, wrote: _Written) -> int:
    """The first, the last and some pictures between are those that were meant. Encoding changes them a little.
    Returns how many were compared."""
    places = {len(new) - 1 if place < 0 else place: small for place, small in sorted(wrote.samples.items())}
    if 0 not in places or len(new) - 1 not in places:
        raise MediaError(PROBLEM, "The first or the last picture was not kept for comparing.")
    with FrameReader(made, new) as reader:
        for place, wanted in sorted(places.items()):
            off = float(np.abs(_small(reader.frame(place, exact=True)) - wanted).mean())
            if off > 0.03:
                name = {0: "first", len(new) - 1: "last"}.get(place, f"{place + 1}.")
                raise MediaError(PROBLEM, f"The {name} picture is not the right one (difference {off:.1%}).")
    return len(places)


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
                 cut: Cut, head: float = 0.0) -> None:
    """For a range: the sound fits the source to a few milliseconds, and nothing reaches out of it. ``head``: how
    many seconds of pictures are missing at the beginning, which only happens when frames may be left out."""
    written = wrote.map.written
    tail = index.time(cut.stop) - index.time(written[-1] + 1)  # And at the end.
    pictures = cut.seconds - head - tail
    length, start = new.duration, index.time(written[0])
    if abs(length - pictures) > 0.05 + float(new.time_base):
        raise MediaError(PROBLEM, f"It should last {pictures:.3f} s and lasts {length:.3f} s.")
    for (kind, source, _, _), track in zip([t for t in wrote.tracks if t[0] == "audio"], made.audio, strict=True):
        assert kind == "audio"
        # Measured from the first picture that is there, in both files.
        off = cutting.apart((info, index, source), (made, new, track.index), start, min(length, pictures))
        if off and max(map(abs, off)) > 0.012:
            raise MediaError(PROBLEM, f"The sound is {max(off, key=abs) * 1000:+.0f} ms away from the pictures.")
        if not off and not cutting.silent(info, index, source, start, pictures) and \
                cutting.silent(made, new, track.index, 0.0, length):
            raise MediaError(PROBLEM, "A sound track is silent that should not be.")
    texts = {t.index: t.codec for t in made.subtitles}
    length = cut.seconds  # From here on: the whole range, which sound and subtitles still fill.
    with open_input(partial) as out:
        origin = float(int(new.pts[0]) * new.time_base) - head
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
