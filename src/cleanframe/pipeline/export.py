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
from ..media import FrameIndex, MediaInfo, planar_format, probe
from ..media.color import to_planar
from ..media.probe import open_input
from ..media.writer import VideoWriter, default_encoder, encoder, supports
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


def estimate_size(info: MediaInfo, frames: int, quality: str) -> int:
    """A rough guess in bytes, for the disk check and the export dialog."""
    if quality == "lossless":
        return int(info.width * info.height * 1.5 * (2 if info.bit_depth > 8 else 1) * frames * 0.45)
    factor = {"smaller": 1.0, "high": 1.6, "very_high": 3.0}[quality]
    return int(info.size_bytes * factor)


def export(info: MediaInfo, index: FrameIndex, compositor: Compositor | None, target: Path,
           settings: ExportSettings, report: Report) -> ExportResult:
    """Encode the whole video with results blended in, copying every other track unchanged.

    ``compositor`` may be None to only drop subtitle tracks. The target appears only once it has been checked.
    """
    target = Path(target).resolve()
    if _same_file(target, Path(info.path)):
        raise CleanFrameError("The export would replace your original video.", "Choose a different name or folder.")
    target.parent.mkdir(parents=True, exist_ok=True)
    pix_fmt = planar_format(info.pix_fmt)
    enc = encoder(settings.encoder) if settings.encoder else default_encoder(info, pix_fmt, target.suffix.lower())
    if not supports(enc.id, pix_fmt, (info.width, info.height)):
        raise MediaError(
            f"{enc.label} cannot write this video's {info.bit_depth}-bit format on this computer.",
            "Choose another codec. CleanFrame will not reduce the colour depth without asking.")
    need = estimate_size(info, len(index), settings.quality)
    free = shutil.disk_usage(target.parent).free
    if free < need:
        raise CleanFrameError(f"There may not be enough disk space: about {need / 1e9:.1f} GB is needed and "
                              f"{free / 1e9:.1f} GB is free.", "Free some space or export to another drive.")

    if compositor and (gap := compositor.first_gap()) is not None:
        raise CleanFrameError(f"Frame {gap + 1} has not been repaired yet, so the export was not started.",
                              "Export again to make the missing part. Everything finished so far is kept.")
    # A new, random name, so that no existing file can be in the way or be mistaken for ours.
    handle, name = tempfile.mkstemp(suffix=target.suffix, prefix=f"{target.stem[:60]}.exporting-", dir=target.parent)
    os.close(handle)
    partial = Path(name)
    if os.name == "posix":  # Temporary files are private; an export should be like any other new file.
        mask = os.umask(0)
        os.umask(mask)
        partial.chmod(0o666 & ~mask)
    try:
        notes, written, copied, times = _encode(info, index, compositor, partial, enc.id, settings, report)
        report("Checking the result", 0.0)
        notes += _validate(partial, info, index, written, copied)
        os.replace(partial, target)
    except OSError as exc:
        if exc.errno == errno.ENOSPC:
            raise CleanFrameError("The disk is full, so the export was stopped.",
                                  "Free some space or choose another drive. Finished AI work has been kept.") from exc
        raise
    finally:
        partial.unlink(missing_ok=True)
    report("Checking the result", 1.0)
    return ExportResult(str(target), enc.id, written, target.stat().st_size, notes, *times)


def _same_file(a: Path, b: Path) -> bool:
    """Also true for another spelling of the path, a link, or a second name for the same file."""
    try:
        return a == b or os.path.samefile(a, b)
    except OSError:
        return False


def _encode(info: MediaInfo, index: FrameIndex, compositor: Compositor | None, partial: Path, encoder_id: str,
            settings: ExportSettings, report: Report) -> tuple[list[str], int, Counter, tuple[float, float]]:
    writer: VideoWriter | None = None
    waiting: list[av.Packet] = []
    copied: Counter = Counter()
    damaged = written = 0
    blending = encoding = 0.0
    ok = False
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
                    began = time.perf_counter()
                    done = compositor.apply(frame, i).frame if compositor else to_planar(frame)
                    blending += time.perf_counter() - began
                    if writer is None:
                        writer = VideoWriter(partial, source, info, done, encoder_id, settings.quality,
                                             keep_subtitles=settings.keep_subtitles)
                        copied.update(dict.fromkeys(writer.copied, 0))
                        for p in waiting:
                            copied[p.stream_index] += writer.copy(p)
                        waiting.clear()
                    done.time_base = index.time_base
                    began = time.perf_counter()
                    writer.write(done)
                    encoding += time.perf_counter() - began
                    written += 1
                    if written % 4 == 0:
                        report("Exporting", min(1.0, written / len(index)))
            if writer is None:
                raise MediaError("No frames could be read from the video.", "The file may be damaged.")
            copied = Counter({i: copied[i] for i in writer.copied})  # In the order the tracks were added.
            ok = True
        finally:
            if writer is not None:
                writer.close(flush=ok)
    notes = writer.notes
    if damaged:
        notes.append(f"{damaged} damaged part(s) of the video could not be read and were skipped.")
    return notes, written, copied, (round(blending, 2), round(encoding, 2))


def _packets(container: av.container.InputContainer) -> Counter:
    counts: Counter = Counter()
    for packet in container.demux():
        if packet.size:
            counts[packet.stream_index] += 1
    return counts


def _validate(partial: Path, info: MediaInfo, index: FrameIndex, written: int, copied: Counter) -> list[str]:
    """Compare the new file with what should be in it. Raises if it is not a faithful copy."""
    _, new = probe(partial)
    problem = "The exported file did not pass its final check, so it was discarded."
    if len(new) != written:
        raise MediaError(problem, f"Expected {written} frames and found {len(new)}.")
    notes = []
    if written == len(index):
        old_t = (index.pts - index.pts[0]) * float(index.time_base)
        new_t = (new.pts - new.pts[0]) * float(new.time_base)
        drift = float(np.abs(old_t - new_t).max())
        allowed = float(max(index.time_base, new.time_base, Fraction(1, 1000))) * 1.01
        if drift > allowed:
            raise MediaError(problem, f"Frame timing moved by {drift * 1000:.1f} ms.")
    else:
        notes.append(f"The source has {len(index)} frames but only {written} could be decoded.")
    with open_input(partial) as out:
        counts = _packets(out)
        streams = [(s.index, s.type) for s in out.streams]
    # Copied tracks come after the video, in the order they were added.
    kinds = {t.index: t.kind for t in [*info.audio, *info.subtitles]}
    expected = [(kinds[i], n) for i, n in copied.items()]
    for kind, what in (("audio", "sound"), ("subtitle", "subtitles")):
        wanted = [n for k, n in expected if k == kind]
        found = [counts[i] for i, k in streams if k == kind]
        # MP4 fills silences between subtitles with empty ones, so there may be more of those.
        enough = found == wanted if kind == "audio" else (
            len(found) == len(wanted) and all(f >= w for f, w in zip(found, wanted, strict=True)))
        if not enough:
            raise MediaError(problem, f"The {what} should have {wanted or 'no'} packets per track and has "
                                      f"{found or 'none'}.")
    log.info("Validated export: %d frames, copied tracks %s", written, expected)
    return notes
