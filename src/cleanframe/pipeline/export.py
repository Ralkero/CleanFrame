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
from dataclasses import asdict, dataclass, field
from fractions import Fraction
from pathlib import Path

import av
import numpy as np

from .. import guard
from ..errors import Cancelled, CleanFrameError, MediaError
from ..media import FrameIndex, FrameReader, MediaInfo, planar_format, probe
from ..media import cut as cutting
from ..media.color import planes, to_planar
from ..media.cut import Copied, Cut, Encoded
from ..media.probe import open_input
from ..media.writer import KEEP, VideoWriter, default_encoder, encoder, supports
from ..project import ExportSettings
from . import integrity
from .composite import Compositor
from .integrity import FAILED, INCONCLUSIVE, NOT_APPLICABLE, PASSED, RECOVER, STRICT, Frames, IntegrityError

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
           replace: bool = False, began: Callable[[Path], None] = lambda _path: None,
           recover: bool = False, finished: Callable[[Path, dict], None] = lambda _path, _result: None
           ) -> ExportResult:
    """Encode the video with results blended in. The target appears only once it has been checked.

    Every frame has to be there, or nothing is saved. With ``recover``, frames that cannot be read are left out and
    listed in the result's ``integrity``.

    ``compositor`` may be None to only drop subtitle tracks. ``span`` exports the frames ``[start, stop)`` alone; see
    media/cut.py for what happens to the sound then. Otherwise every other track is copied unchanged. Without
    ``replace``, a file that already has the name is kept, and the new one gets a number. ``began`` hears the name of
    the unfinished file, which only a crash leaves behind. ``finished`` hears the name of the file once it is complete
    and checked, and what will be reported of it, before it gets its final name: from then on it is never removed
    here, whatever happens.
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
    whole = False  # From the moment the file is complete and checked it is never removed here.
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

        def result(path: Path, at: Path) -> ExportResult:
            return ExportResult(str(path), encoder_id, wrote.frames, at.stat().st_size, list(wrote.notes),
                                round(wrote.blending, 2), round(wrote.encoding, 2), start, _said(info, cut), checked,
                                verdict)

        whole = True
        partial = _finished(partial)
        finished(partial, {**asdict(result("", partial)), "expect": sample(partial)})
        try:
            placed = _publish(partial, target, replace)
        except OSError as exc:
            # The video is whole and checked; only its name could not be given. Deleting it now would throw away the
            # work for nothing, so it stays where it is, and the message says where.
            raise _unpublished(exc, partial, target, asdict(result("", partial))) from exc
        verdict = integrity.published(verdict, placed.name, target.name)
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
        if not whole:
            _discard(partial)
    try:
        report("Checking the result", 1.0)
    except Cancelled:
        pass  # The video is saved under its name. A stop that comes now has nothing left to stop.
    return result(target, target)


def _discard(partial: Path) -> None:
    """Remove the unfinished file. If that fails, the export is not wrong because of it."""
    try:
        partial.unlink(missing_ok=True)
    except OSError:
        log.warning("The unfinished file %s could not be removed", partial, exc_info=True)


class PublishError(CleanFrameError):
    """The video is finished and checked, and could not be given its name. It was kept: ``details`` says where
    (``kept``), what name it was to get (``target``), and what a finished export would have reported (``result``).
    This is a failure of its own kind, not one of reconstructing or encoding, and nothing has to be made again."""


class NoFreeName(OSError):
    """Every name that was tried is taken."""


class _Unfit(OSError):
    """A copy under the new name did not come out as the video. ``left``: the empty file that still has the name."""

    left = ""


def _publish(partial: Path, target: Path, replace: bool) -> Path:
    """Give a finished file its name. If something else has that name by now, and replacing it was not agreed to, the
    new file gets a number. Returns where it is.

    Without ``replace`` no step of this writes over, removes or renames anything that has a name already: the name
    is taken in one step that fails if it exists (``_atomic``), or the video is copied into a file that this call
    made new (``_copy_new``). Looking whether the name is free and then renaming would not do, however the looking
    is done, and is not done anywhere here. An error leaves ``partial`` where it is, with everything in it."""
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
    raise NoFreeName(errno.EEXIST, "every name up to the number 9999 is taken", str(target))


def _place(partial: Path, out: Path) -> None:
    """Move ``partial`` to the name ``out``, or raise FileExistsError if there is something with that name."""
    if not _atomic(partial, out):
        _copy_new(partial, out)
        _discard(partial)  # It is published. Failing to remove the first copy is not a failed export.


def _atomic(partial: Path, out: Path) -> bool:
    """Give the file the name ``out`` in one step of the system that fails if the name is taken. FileExistsError if
    it is; False if this system and this file system have no such step, and then nothing has happened."""
    if os.name == "nt":
        os.rename(partial, out)  # Windows refuses to rename onto an existing name, as one step.
        return True
    if _rename_new(partial, out):
        return True
    try:
        _link(partial, out)  # A second name for the same file: fails if the name is taken, as one step.
    except FileExistsError:
        raise
    except OSError:  # A file system without such links (FAT, some network and phone storage), or not allowed.
        return False
    # It is published. The first name is only left over now, and failing to remove it is not a failed export.
    _discard(partial)
    return True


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


def _copy_new(partial: Path, out: Path) -> None:
    """Where the system has no step that names a file only if the name is free: make a new file with the name, which
    fails if anything has it, and copy the video into the file that was made, through the handle that making it
    gave. FileExistsError if the name is taken, at the start or by the end.

    Nothing here acts on the name after that first step. If another program puts its own file there meanwhile, in
    whatever way and at whatever moment, the bytes still go into the file made here, which then has no name any more,
    and theirs is not touched; the name is found to lead elsewhere at the end and the caller takes the next one. What
    was written is read back and compared before it counts, so a file that somebody else wrote into is not called the
    video. A copy that fails is emptied through the handle and its name is left alone: removing "the file with this
    name" could remove somebody else's.

    The price: while the copy runs, an unfinished file has the name, and a crash leaves it there, beside the complete
    one that it was copied from."""
    import hashlib

    flags = os.O_CREAT | os.O_EXCL | os.O_RDWR | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        handle = os.open(out, flags, 0o666)
    except FileExistsError:
        raise
    except OSError as exc:
        # Windows says "access denied" and Linux "is a directory" when a folder has the name. Nothing was made, and
        # nothing follows from this look: it only gives the refusal its right name.
        if os.path.lexists(out):
            raise FileExistsError(errno.EEXIST, "The name is taken", str(out)) from exc
        raise
    try:
        mine = os.fstat(handle)
        try:
            wrote, size = hashlib.sha256(), 0
            with open(partial, "rb") as source:
                while block := source.read(1 << 20):
                    wrote.update(block)
                    size += len(block)
                    view = memoryview(block)
                    while view:
                        view = view[os.write(handle, view) :]
            os.fsync(handle)
            os.lseek(handle, 0, os.SEEK_SET)
            there, read = hashlib.sha256(), 0
            while block := os.read(handle, 1 << 20):
                there.update(block)
                read += len(block)
            if read != size or there.digest() != wrote.digest():
                raise _Unfit(errno.EIO, "what arrived under the new name is not the video that was written", str(out))
        except BaseException as exc:
            try:
                os.ftruncate(handle, 0)
            except OSError:
                log.warning("The unfinished copy %s could not be emptied", out, exc_info=True)
            if isinstance(exc, OSError) and not isinstance(exc, _Unfit):
                failed = _Unfit(exc.errno, exc.strerror or str(exc), str(out))
                failed.left = str(out)
                raise failed from exc
            if isinstance(exc, _Unfit):
                exc.left = str(out)
            raise
        try:
            now = os.stat(out, follow_symlinks=False)
            same = (now.st_dev, now.st_ino) == (mine.st_dev, mine.st_ino)
        except OSError:
            same = False
        if not same:
            raise FileExistsError(errno.EEXIST, "The name was taken by something else", str(out))
    finally:
        os.close(handle)


def _finished(partial: Path) -> Path:
    """The file is complete and has passed every check. Say so in its name (``.finished-`` for ``.exporting-``), so
    that nothing that tidies up unfinished exports can take it for one, in this run or after a crash. Returns the
    name it has now, which stays the old one where the system cannot rename without the risk of replacing."""
    try:
        with open(partial, "rb+") as f:
            os.fsync(f.fileno())  # On the disk, before anything counts on it.
    except OSError:
        log.warning("The finished file %s could not be flushed to disk", partial, exc_info=True)
    new = partial.with_name(partial.name.replace(".exporting-", ".finished-", 1))
    if new == partial:
        return partial
    try:
        return new if _atomic(partial, new) else partial
    except OSError:
        return partial


def sample(path: Path) -> dict:
    """Enough of a file to know it again: its size and a checksum of its beginning and its end."""
    import hashlib

    size, total = path.stat().st_size, hashlib.sha256()
    with open(path, "rb") as f:
        total.update(f.read(1 << 20))
        if size > 2 << 20:
            f.seek(size - (1 << 20))
            total.update(f.read(1 << 20))
    return {"size": size, "sample": total.hexdigest()}


def publish_kept(kept: Path, target: Path, replace: bool, report: Report, *, expect: dict | None = None,
                 source: str = "") -> Path:
    """Give a finished export that could not be named before its name now, in its folder or in another one. Nothing
    is decoded, reconstructed or encoded. ``expect``: what ``sample`` said of the file when it was finished.
    Returns where the video is. A ``PublishError`` leaves the kept file as it was."""
    kept, target = Path(kept), Path(target).resolve()
    if not kept.is_file():
        raise CleanFrameError(f"The finished video “{kept.name}” is not there any more.",
                              "Export again. Finished AI work has been kept.")
    if expect and sample(kept) != {k: expect.get(k) for k in ("size", "sample")}:
        raise CleanFrameError(f"“{kept.name}” is not the video that was finished: it has been changed since.",
                              "Export again. Finished AI work has been kept.")
    if source and _same_file(target, Path(source)):
        raise CleanFrameError("The export would replace your original video.", "Choose a different name or folder.")
    report("Saving the finished video", 0.0)
    moved = None
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        if not _same_file(target.parent, kept.parent):
            # Another folder, perhaps another drive: a copy there first, under a name of its own, compared with the
            # original. Then it is named as any export is.
            size = kept.stat().st_size
            free = shutil.disk_usage(target.parent).free
            if free < size:
                raise OSError(errno.ENOSPC, f"{size / 1e9:.1f} GB is needed and {free / 1e9:.1f} GB is free")
            handle, name = tempfile.mkstemp(suffix=target.suffix, prefix=f"{target.stem[:60]}.exporting-",
                                            dir=target.parent)
            moved = Path(name)
            import hashlib

            wrote, done = hashlib.sha256(), 0
            with os.fdopen(handle, "wb") as out, open(kept, "rb") as f:
                while block := f.read(1 << 22):
                    out.write(block)
                    wrote.update(block)
                    done += len(block)
                    report("Saving the finished video", 0.9 * done / max(size, 1))
                out.flush()
                os.fsync(out.fileno())
            there = hashlib.sha256()
            with open(moved, "rb") as f:
                while block := f.read(1 << 22):
                    there.update(block)
            if there.digest() != wrote.digest():
                raise OSError(errno.EIO, "the copy in the new folder is not the same as the finished video")
        placed = _publish(moved or kept, target, replace)
    except OSError as exc:
        if moved:
            _discard(moved)
        raise _unpublished(exc, kept, target, {}) from exc
    except BaseException:  # Stopped while copying. The copy is this call's own and unfinished; the video stays kept.
        if moved:
            _discard(moved)
        raise
    if moved:
        _discard(kept)  # The video is where it was wanted. The copy that was kept is not needed any more.
    report("Saving the finished video", 1.0)
    return placed


def _unpublished(exc: OSError, kept: Path, target: Path, result: dict) -> PublishError:
    """The error for a finished video that has no name yet. It stays where it is; the message says where."""
    there = kept.is_file()
    why = (f"no free name was found for it ({exc.strerror})" if isinstance(exc, NoFreeName) else
           exc.strerror or str(exc)).rstrip(".")
    left = getattr(exc, "left", "")
    hint = ((f"It is complete and was kept in the same folder as “{kept.name}”. Save it under another name or in "
             "another folder (Queue ▸ Save elsewhere…), or give that file the name you want yourself. Nothing has to "
             "be reconstructed or encoded again.") if there else "Export again, or choose another folder.")
    if left:
        hint += f" An empty file named “{Path(left).name}” was left behind and can be deleted."
    error = PublishError(f"The video is finished, but it could not be saved as “{target.name}”: {why}.", hint)
    if result.get("integrity"):  # The checks of the file stand as they are; that it has no name is one more.
        result = {**result, "integrity": integrity.unpublished(result["integrity"], kept.name if there else "", why)}
    error.details = {"kept": str(kept) if there else "", "target": str(target), "publication": True,
                     "reason": why, "left": left, "result": result,
                     "expect": sample(kept) if there else {}}
    return error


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
                        if frame.pts is None:
                            wrote.map.untimed += 1
                        else:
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
            # What the reader passed over on its way, as an export of the whole video counts it. (The reader begins
            # a little before the part, so one of these may lie just before it.)
            wrote.map.damaged += reader.damaged
            wrote.map.untimed += reader.untimed
            wrote.map.strangers += reader.strangers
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
    seen: set[int] = set()
    wrote.map.copied = True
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
                        elif i in seen:
                            # A copy holds what the video holds, so this picture would be in the new file twice at
                            # one time. Leaving it out is not possible either: others may be built on it.
                            raise UNCOPYABLE
                        else:
                            seen.add(i)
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
                        try:
                            writer.copy_picture(ready)
                        except av.FFmpegError as exc:  # The new file does not take pictures in such an order.
                            raise UNCOPYABLE from exc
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


UNCOPYABLE = MediaError(
    "The pictures of this video cannot be copied as they are: two of them have the same time, or they are not stored "
    "in an order that a new file can take.", "Nothing was saved. Choose a video codec instead of copying; the export "
    "then says which pictures it could not use.")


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
    # ``verify``: the order in which the new file's pictures are shown is established, by decoding them where its
    # list of pictures cannot say (any codec that stores them in another order, which is most).
    made, new = probe(partial, verify=True)
    source = np.asarray(frames.written, np.int64)

    def fail(check: str, detail: str) -> IntegrityError:
        checks[check] = FAILED
        return IntegrityError(PROBLEM, detail, frames.report(checks))

    # Every frame that was handed to the encoder is in the file, and in strict mode those are all that were asked for.
    # ``new`` holds each time once and in order, which is what a list of frames is for and would hide a picture that
    # is there twice, has no time, or comes out of order. What the file gave before that is in ``audit``, and is
    # what counts here (see ``media.probe.timing_audit``).
    audit = new.audit
    if audit["truncated"]:
        raise fail("frames", "The new file breaks off before its end.")
    # A copy stores what the video stores, piece for piece, so it is held to the video's own list; anything that
    # was encoded here has one piece for each frame.
    theirs = index.audit.get("packets") if kept and frames.expected == len(index) else None
    stored = theirs["count"] if theirs else len(source)
    if audit["raw"] != len(source) or audit["missing_pts"]:
        odd = [f"{n} {what}" for n, what in ((audit["duplicate"], "at a time that another one has"),
                                             (audit["missing_pts"], "without a time")) if n]
        raise fail("frames", f"{len(source)} frames were written and the file has {audit['raw']} pictures"
                             + (f", {' and '.join(odd)}." if odd else "."))
    # The file's own list of what it stores. A decoder may pass over a picture that is stored twice, and the file
    # is still not the one that was written.
    listed = audit.get("packets") or {}
    if listed and (listed["count"] != stored or listed["duplicate"] or (listed["missing_pts"] and not theirs)):
        odd = [f"{n} {what}" for n, what in ((listed["duplicate"], "at a time that another one has"),
                                             (listed["missing_pts"], "without a time")) if n]
        raise fail("frames", f"{len(source)} frames were written and the file stores {listed['count']} pictures"
                             + (f", {' and '.join(odd)}." if odd else "."))
    if len(new) != len(source):
        raise fail("frames", f"{len(source)} frames were written and the file has {len(new)}.")
    if frames.mode == STRICT and not frames.complete():
        raise fail("source", f"It should have {frames.expected} frames and has {len(source)}: "
                             f"{integrity.words(frames.missing())} of the source are missing.")
    checks["frames"] = PASSED
    checked = [f"{len(source):,} frames"]
    if audit["duplicate"] or audit["out_of_order"] or (len(new) > 1 and not (np.diff(new.pts) > 0).all()):
        raise fail("order", "Two frames of the file have the same time, or are in the wrong order.")
    if not audit.get("order_known"):
        raise fail("order", "The order in which the pictures of the file are shown could not be established.")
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
    looked = 0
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
    # For a whole video, sound and subtitles are copied piece by piece, and the pieces were counted: that is all that
    # "passed" says of them, and ``evidence`` says so. For a part, the sound is also measured against the source
    # below, where it can be heard.
    pieces = {kind: ", ".join(f"{n:,}" for k, _, n, _ in wrote.tracks if k == kind) for kind in kinds}
    # ``method``: "packets" is the file's own list of pictures, read whole and without decoding them; "decoded" means
    # every picture was decoded to learn its time, which is done when the list alone cannot say.
    how = {"method": audit["method"], "pictures": audit["raw"]}
    evidence = {"frames": {"kind": "counted", **how}, "order": {"kind": "every frame", **how},
                "timing": {"kind": "every frame", **how},
                "pictures": {"kind": "copied"} if kept else {"kind": "sampled", "compared": looked,
                                                              "of": len(source)},
                "size": {"kind": "read from the file"}, "chapters": wrote.chapters}
    if "audio" in kinds:
        evidence["sound"] = {"kind": "counted", "pieces": pieces["audio"]}
    if "subtitle" in kinds:
        evidence["subtitles"] = {"kind": "counted", "pieces": pieces["subtitle"], "range": bool(cut)}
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
            heard = _check_times(partial, made, new, info, index, wrote, cut, head)
        except MediaError as exc:
            raise fail("subtitles" if "subtitle" in exc.hint else "sound", exc.hint) from exc
        if heard:
            # A track that is silent wherever it was listened to fits anywhere, so nothing was measured. That is
            # not a pass: it is not known.
            measured = [h for h in heard if h["places"]]
            evidence["sound"] = {"kind": "measured" if measured else "silent", "pieces": pieces["audio"],
                                 "places": sum(h["places"] for h in heard),
                                 "worst_ms": max((h["worst_ms"] for h in measured), default=0.0),
                                 "unmeasured": len(heard) - len(measured)}
            if len(measured) < len(heard):
                checks["sound"] = INCONCLUSIVE
        if heard and checks["sound"] == PASSED:
            checked.append("the sound against the source")
        checked.append("that sound and subtitles stay within the range")
    log.info("Validated export: %d of %d frames, other tracks %s", len(source), frames.expected, wrote.tracks)
    verdict = frames.report(checks, timing_ms=round(float(drift.max()) * 1000, 3), shift_ms=round(head * 1000, 3),
                            pictures_compared=looked, evidence=evidence,
                            sound_compared={"measured": "with the source", "silent": "not possible: it is silent"}.get(
                                evidence.get("sound", {}).get("kind"), "by counting its pieces")
                            if "audio" in kinds else "")
    verdict["counts"]["in_file"] = audit["raw"]
    # What was known of the times of the video's own pictures when it was opened. If something is odd there, the
    # frames that it concerns are in ``missing``, ``repeated`` and ``late`` above, counted as they were decoded.
    verdict["source_timing"] = {k: index.audit[k] for k in ("method", "raw", "missing_pts", "duplicate",
                                                             "out_of_order", "truncated", "normalized")}
    return checked, verdict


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
                 cut: Cut, head: float = 0.0) -> list[dict]:
    """For a range: the sound fits the source to a few milliseconds, and nothing reaches out of it. ``head``: how
    many seconds of pictures are missing at the beginning, which only happens when frames may be left out. Returns for
    each sound track at how many places it could be measured (``places``, none if it is silent there) and the
    largest distance found (``worst_ms``)."""
    heard = []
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
        heard.append({"places": len(off), "worst_ms": round(max(map(abs, off), default=0.0) * 1000, 1)})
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
    return heard
