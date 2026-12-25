"""Reading what a video file is, without decoding it."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from fractions import Fraction
from pathlib import Path

import av
import numpy as np

from ..errors import MediaError

HDR_TRANSFERS = {16: "HDR10 / PQ", 18: "HLG"}


@dataclass(frozen=True)
class TrackInfo:
    index: int
    kind: str
    codec: str
    language: str = ""
    title: str = ""
    detail: str = ""

    def label(self) -> str:
        parts = [p for p in (self.language, self.title, self.codec, self.detail) if p]
        return " · ".join(parts)


class FrameIndex:
    """Presentation time of every frame, from packet timestamps.

    This is what makes the timeline frame-accurate on variable frame rate video: frame ``i`` is the i-th
    frame shown, whatever its timing.
    """

    def __init__(self, pts: np.ndarray, time_base: Fraction, durations: np.ndarray | None = None) -> None:
        self.pts = np.asarray(pts, dtype=np.int64)
        self.time_base = time_base
        gaps = np.diff(self.pts)
        self._typical = int(np.median(gaps)) if len(gaps) else 1
        last = self._typical
        if durations is not None and len(durations) and durations[-1] > 0:
            last = int(durations[-1])
        self.last_duration = max(1, last)
        self.keys = np.zeros(0, np.int64)  # Frames that can be decoded without any other, if the file says so.

    def __len__(self) -> int:
        return len(self.pts)

    def time(self, i: int) -> float:
        """Seconds since the first frame. ``i == len`` gives the end of the video."""
        if not len(self.pts):
            return 0.0
        if i >= len(self.pts):
            ticks = self.pts[-1] - self.pts[0] + self.last_duration
        else:
            ticks = self.pts[max(0, i)] - self.pts[0]
        return float(int(ticks) * self.time_base)

    def at_time(self, seconds: float) -> int:
        """The frame on screen at this time."""
        ticks = float(Fraction(seconds).limit_denominator(10**9) / self.time_base) + int(self.pts[0])
        i = int(np.searchsorted(self.pts, ticks + 1e-6, side="right")) - 1
        return min(max(i, 0), len(self.pts) - 1)

    def lookup(self, pts: int) -> int | None:
        i = int(np.searchsorted(self.pts, pts))
        return i if i < len(self.pts) and self.pts[i] == pts else None

    @property
    def duration(self) -> float:
        return self.time(len(self.pts))

    @property
    def is_variable(self) -> bool:
        """True when gaps differ by more than timestamp rounding can explain."""
        gaps = np.diff(self.pts)
        return bool(len(gaps)) and int(gaps.max() - gaps.min()) > max(2, self._typical // 20)


@dataclass
class MediaInfo:
    path: str
    size_bytes: int
    mtime_ns: int
    container: str
    codec: str
    width: int
    height: int
    pix_fmt: str
    bit_depth: int
    sar: tuple[int, int]
    rotation: int
    frame_rate: float
    colorspace: int
    color_range: int
    color_primaries: int
    color_trc: int
    video_stream: int
    audio: list[TrackInfo] = field(default_factory=list)
    subtitles: list[TrackInfo] = field(default_factory=list)
    other: list[TrackInfo] = field(default_factory=list)
    chapters: int = 0
    interlaced: bool = False
    warnings: list[str] = field(default_factory=list)
    fingerprint: str = ""  # Of the compressed pictures themselves, so a renamed or remuxed file keeps it.

    @property
    def hdr(self) -> str:
        return HDR_TRANSFERS.get(self.color_trc, "")

    @property
    def display_size(self) -> tuple[int, int]:
        """Size as shown on screen, after pixel aspect ratio and rotation."""
        w = round(self.width * self.sar[0] / self.sar[1])
        return (self.height, w) if self.rotation % 180 else (w, self.height)

    def identity(self) -> dict:
        return {"path": self.path, "size": self.size_bytes, "mtime_ns": self.mtime_ns,
                "fingerprint": self.fingerprint}

    def unchanged(self) -> bool:
        """Is the file on disk still the one that was probed? Cheap enough to ask before every job."""
        try:
            stat = Path(self.path).stat()
        except OSError:
            return False
        return (stat.st_size, stat.st_mtime_ns) == (self.size_bytes, self.mtime_ns)

    def to_dict(self) -> dict:
        return asdict(self)


def open_input(path: str | Path) -> av.container.InputContainer:
    path = Path(path)
    if not path.is_file():
        raise MediaError(f"The file no longer exists: {path}")
    try:
        return av.open(str(path), metadata_errors="replace")
    except (av.FFmpegError, OSError) as exc:
        raise MediaError(
            f"CleanFrame could not open “{path.name}”.",
            "The file may be damaged, incomplete, or not a video. If it plays elsewhere, try re-saving it "
            f"as MKV or MP4 first.\n\nDetails: {exc}",
        ) from exc


def _track(stream: av.stream.Stream, kind: str) -> TrackInfo:
    codec = getattr(getattr(stream, "codec_context", None), "name", "") or "unknown"
    detail = ""
    if kind == "audio":
        detail = f"{stream.codec_context.sample_rate / 1000:g} kHz, {stream.codec_context.layout.name}"
    return TrackInfo(
        stream.index, kind, codec, stream.metadata.get("language", ""), stream.metadata.get("title", ""), detail
    )


def probe(path: str | Path) -> tuple[MediaInfo, FrameIndex]:
    """Describe a video and index its frames. Reads the whole file once, so call it off the UI thread."""
    path = Path(path).resolve()
    stat = path.stat() if path.is_file() else None
    with open_input(path) as container:
        videos = [s for s in container.streams.video if not s.disposition & av.stream.Disposition.attached_pic]
        if not videos:
            raise MediaError(f"“{path.name}” has no video in it.", "Choose a file that contains moving pictures.")
        stream = videos[0]
        ctx = stream.codec_context
        if not ctx.pix_fmt or not ctx.width:
            raise MediaError(f"The video in “{path.name}” cannot be decoded.", "The file may be damaged.")

        first = None
        try:
            for frame in container.decode(stream):
                first = frame
                break
        except av.FFmpegError as exc:
            raise MediaError(f"The video in “{path.name}” cannot be decoded.", f"Details: {exc}") from exc
        if first is None:
            raise MediaError(f"“{path.name}” contains no readable frames.", "The file may be incomplete.")

        fmt = av.VideoFormat(ctx.pix_fmt)
        sar = stream.sample_aspect_ratio
        info = MediaInfo(
            path=str(path),
            size_bytes=stat.st_size,
            mtime_ns=stat.st_mtime_ns,
            container=container.format.name,
            codec=ctx.name,
            width=ctx.width,
            height=ctx.height,
            pix_fmt=ctx.pix_fmt,
            bit_depth=max(c.bits for c in fmt.components),
            sar=(sar.numerator, sar.denominator) if sar else (1, 1),
            rotation=int(first.rotation) % 360,
            frame_rate=float(stream.average_rate or stream.guessed_rate or 0),
            colorspace=int(first.colorspace),
            color_range=int(first.color_range),
            color_primaries=int(first.color_primaries),
            color_trc=int(first.color_trc),
            video_stream=stream.index,
            chapters=len(container.chapters()),
            interlaced=bool(first.interlaced_frame),
        )
        for s in container.streams:
            if s.index == stream.index:
                continue
            if s.type == "audio":
                info.audio.append(_track(s, "audio"))
            elif s.type == "subtitle":
                info.subtitles.append(_track(s, "subtitle"))
            else:
                info.other.append(TrackInfo(s.index, s.type or "data", "", s.metadata.get("language", "")))
        side = {str(getattr(d.type, "name", d.type)) for d in first.side_data}
        time_base = stream.time_base

    index, info.fingerprint = _index_frames(path, info.video_stream, time_base,
                                            f"{info.codec} {info.width}x{info.height}")
    if len(index) == 0:
        raise MediaError(f"“{path.name}” contains no readable frames.", "The file may be incomplete.")

    if info.interlaced:
        info.warnings.append(
            "This video is interlaced. CleanFrame treats it as progressive, so fast motion may show combing "
            "inside the cleaned area. Deinterlace it first for best results."
        )
    if any("DOVI" in s for s in side):
        info.warnings.append("Dolby Vision metadata cannot be kept. The export will play as its HDR10/SDR base.")
    if any("DYNAMIC_HDR" in s for s in side):
        info.warnings.append("HDR10+ dynamic metadata cannot be kept. The export will be standard HDR10.")
    if info.hdr:
        info.warnings.append(
            f"This is {info.hdr} video. It is exported as {info.hdr}, never converted to SDR, but the preview "
            "here is not tone-mapped, so colours look flatter than on an HDR display."
        )
    if any(c.is_alpha for c in av.VideoFormat(info.pix_fmt).components):
        info.warnings.append("This video has transparency, which cannot be kept in the export.")
    return info, index


def _index_frames(path: Path, stream_index: int, time_base: Fraction, kind: str) -> tuple[FrameIndex, str]:
    """Frame times, and a hash of every compressed picture. The file is read for the first, so the second is free."""
    digest = hashlib.sha256(kind.encode())
    with open_input(path) as container:
        stream = container.streams[stream_index]
        pts, durations, keys, complete = [], [], [], True
        try:
            for packet in container.demux(stream):
                if packet.size == 0:
                    continue
                digest.update(packet)
                if packet.pts is None:
                    complete = False
                elif not packet.is_discard:
                    pts.append(packet.pts)
                    durations.append(packet.duration or 0)
                    keys.append(packet.is_keyframe)
        except av.FFmpegError:
            pass  # A truncated file still has the frames read so far.
    if complete and len(set(pts)) == len(pts):
        order = np.argsort(np.asarray(pts, dtype=np.int64), kind="stable")
        index = FrameIndex(np.asarray(pts, np.int64)[order], time_base, np.asarray(durations, np.int64)[order])
        index.keys = np.flatnonzero(np.asarray(keys)[order])
        digest.update(order.astype("<i8").tobytes())
        return index, digest.hexdigest()[:32]

    # Some AVI and raw streams have no presentation times until they are decoded.
    with open_input(path) as container:
        stream = container.streams[stream_index]
        stream.thread_type = "AUTO"
        pts = [f.pts for f in container.decode(stream) if f.pts is not None]
    return FrameIndex(np.asarray(sorted(set(pts)), np.int64), time_base), digest.hexdigest()[:32]
