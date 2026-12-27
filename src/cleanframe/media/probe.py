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
        # What the file gave before its times were put in order and each kept once: see ``timing_audit``. An index
        # that was made from a plain list of times, by a program or a test, says so and claims nothing.
        self.audit: dict = {"method": "given", "raw": len(self.pts), "missing_pts": 0, "duplicate": 0,
                            "out_of_order": 0, "truncated": False, "normalized": len(self.pts), "examples": [],
                            "suspect": "", "order_known": False}

    def sound(self) -> bool:
        """Whether the list is all there is to know: every picture of the file has one time of its own, they came in
        order where order can be told, and reading did not break off. If not, pictures were left out of the list
        or put in another place, and ``audit`` says how many."""
        a = self.audit
        return not (a["missing_pts"] or a["duplicate"] or a["out_of_order"] or a["truncated"] or a.get("suspect")) \
            and a["raw"] == a["normalized"]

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


def probe(path: str | Path, verify: bool = False) -> tuple[MediaInfo, FrameIndex]:
    """Describe a video and index its frames. Reads the whole file once, so call it off the UI thread.

    ``verify``: also establish the order in which the pictures are shown, by decoding every one of them if the
    file's own list cannot say (``FrameIndex.audit``). For a file that has to be exactly what was written."""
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
                                            f"{info.codec} {info.width}x{info.height}", verify)
    if len(index) == 0:
        if index.audit["missing_pts"]:
            # A bare stream of pictures, without the file around it that says when each is shown.
            raise MediaError(f"“{path.name}” has {index.audit['raw']:,} pictures, and none of them says when it is "
                             "shown.", "Put the video into a file that keeps times, such as MP4 or MKV, and open that.")
        raise MediaError(f"“{path.name}” contains no readable frames.", "The file may be incomplete.")
    if told := timing_words(index.audit):
        info.warnings.append(told)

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


def _index_frames(path: Path, stream_index: int, time_base: Fraction, kind: str,
                  verify: bool = False) -> tuple[FrameIndex, str]:
    """Frame times, and a hash of every compressed picture. The file is read for the first, so the second is free."""
    digest = hashlib.sha256(kind.encode())
    with open_input(path) as container:
        stream = container.streams[stream_index]
        pts, dts, durations, keys, complete, untimed, truncated = [], [], [], [], True, 0, False
        declared = int(stream.frames or 0)  # What the file says of itself, where it does. Kept, and not relied on.
        reorders = bool(getattr(stream.codec_context, "has_b_frames", True))
        try:
            for packet in container.demux(stream):
                if packet.size == 0:
                    continue
                digest.update(packet)
                if packet.pts is None:
                    complete = False
                    untimed += 1
                elif not packet.is_discard:
                    pts.append(packet.pts)
                    dts.append(packet.dts)
                    durations.append(packet.duration or 0)
                    keys.append(packet.is_keyframe)
        except av.FFmpegError:
            truncated = True  # A truncated file still has the frames read so far. That it broke off is kept.
    listed = {"count": len(pts) + untimed, "missing_pts": untimed, "duplicate": len(pts) - len(set(pts))}
    if complete and len(set(pts)) == len(pts):
        # The usual case, and the quick one: the file's own list gives every picture one time of its own.
        times = np.asarray(pts, dtype=np.int64)
        order = np.argsort(times, kind="stable")
        index = FrameIndex(times[order], time_base, np.asarray(durations, np.int64)[order])
        index.keys = np.flatnonzero(np.asarray(keys)[order])
        # Pictures are stored in the order they are decoded in. With a codec that looks ahead that is not the order
        # they are shown in, and a picture may be stored some places later than it is shown: at most sixteen, in
        # any codec. Without such a codec the two orders are the same, and the list says all there is to say. With
        # one, the list says that every picture has a time of its own, and not in which order a decoder shows them.
        place = np.empty(len(times), np.int64)
        place[order] = np.arange(len(times))
        ahead = int((np.arange(len(times)) - place).max(initial=0))
        # A picture cannot be shown before it is decoded, and the order of decoding only goes forward.
        # (Not every file says for every picture when it is decoded; those that it does not say it for are left out.)
        known = np.asarray([d is not None for d in dts], bool)
        stored = np.asarray([d for d in dts if d is not None], np.int64)
        odd = bool(len(stored)) and bool((times[known] < stored).any() or (np.diff(stored) <= 0).any())
        more = {"packets": listed, "stored_ahead": ahead, "codec_reorders": reorders, "declared_frames": declared}
        # ``suspect``: the list does not keep to that. ``order_known``: whether the order of showing is established,
        # by the list alone (no reordering, nothing suspect) or by decoding.
        suspect = ("a picture is to be shown before it can be decoded, or the order of decoding goes back" if odd
                   else "pictures are stored further from their place than the codec explains"
                   if ahead > (REORDER if reorders else 0) else "")
        more["suspect"] = suspect
        index.audit = {"method": "packets", "raw": len(pts), "missing_pts": 0, "duplicate": 0, "out_of_order": 0,
                       "truncated": truncated, "normalized": len(index), "examples": [],
                       "order_known": not reorders and not suspect} | more
        if suspect or (verify and reorders):
            # The list does not keep to that, or the caller has to be sure (the check of an exported file asks):
            # every picture is decoded, which gives the order they are shown in. A healthy video that is only
            # opened is not decoded for this; an export counts what the decoder really gives anyway.
            # The list of frames stays the one from the file either way.
            raw, broke = _decoded_times(path, stream_index)
            index.audit = timing_audit(raw, len(index), "decoded", truncated or broke) | more | {"order_known": True}
        digest.update(order.astype("<i8").tobytes())
        return index, digest.hexdigest()[:32]

    # Some AVI and raw streams have no presentation times until they are decoded. And a list with a time twice, or
    # with none for some picture, says too little: every picture is decoded to learn its time.
    raw, broke = _decoded_times(path, stream_index)
    index = FrameIndex(np.asarray(sorted({t for t in raw if t is not None}), np.int64), time_base)
    index.audit = timing_audit(raw, len(index), "decoded", truncated or broke) | {
        "packets": listed, "declared_frames": declared, "suspect": "", "order_known": True}
    return index, digest.hexdigest()[:32]


REORDER = 16  # How many places later than it is shown a picture can be stored, at most (H.264, HEVC).


def _decoded_times(path: Path, stream_index: int) -> tuple[list, bool]:
    """The time of every picture as the decoder gives them, which is the order they are shown in, and whether
    reading broke off."""
    raw, broke = [], False
    with open_input(path) as container:
        stream = container.streams[stream_index]
        stream.thread_type = "AUTO"
        try:
            for frame in container.decode(stream):
                raw.append(frame.pts)
        except av.FFmpegError:
            broke = True  # What was read so far is what there is.
    return raw, broke


def timing_audit(raw: list, normalized: int, method: str, truncated: bool = False) -> dict:
    """What the times of the pictures were, counted before they are sorted and each kept once, which is what a list
    of frames needs and what would hide a file that is not right. ``raw``: the time of every picture in the order the
    decoder gave them, which is the order they are shown in; None for a picture without a time. A handful of examples
    is kept, the rest is counted, so this stays small however long the video is."""
    seen, last, examples = set(), None, []
    missing = duplicate = backwards = 0
    for n, t in enumerate(raw):
        if t is None:
            missing += 1
            what = "no time"
        elif t in seen:
            duplicate += 1
            what = "a time that an earlier picture has"
        elif last is not None and t < last:
            backwards += 1
            what = "an earlier time than the picture before it"
        else:
            what = ""
        if what and len(examples) < 12:
            examples.append({"picture": n, "pts": t, "what": what})
        if t is not None:
            seen.add(t)
            last = t
    return {"method": method, "raw": len(raw), "missing_pts": missing, "duplicate": duplicate,
            "out_of_order": backwards, "truncated": truncated, "normalized": normalized, "examples": examples}


def timing_words(audit: dict) -> str:
    """For people: what is unusual about the times of a video's pictures. Empty if nothing is."""
    parts = []
    for key, one, many in (("duplicate", "picture has the same time as an earlier one", "pictures have the same time "
                            "as an earlier one"), ("missing_pts", "picture has no time", "pictures have no time"),
                           ("out_of_order", "picture comes with an earlier time than the one before it",
                            "pictures come with an earlier time than the one before them")):
        if n := audit.get(key):
            parts.append(f"{n:,} {one if n == 1 else many}")
    if audit.get("truncated"):
        parts.append("the file breaks off before its end")
    if not parts:
        return ""
    return (f"The times of this video's pictures are not in order: {'; '.join(parts)}. CleanFrame shows "
            f"{audit['normalized']:,} frames, each time once and in order"
            + (f", of the {audit['raw']:,} pictures in the file" if audit["raw"] != audit["normalized"] else "")
            + ". An export says exactly what it could not use.")
