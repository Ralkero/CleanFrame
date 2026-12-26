"""Encoding the cleaned video and carrying everything else over from the source untouched."""

from __future__ import annotations

import ctypes
import logging
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from pathlib import Path

import av
import numpy as np

from .. import guard
from ..errors import MediaError
from . import cut as cutting
from .color import planes
from .probe import MediaInfo

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Encoder:
    """One way to write video. ``quality`` maps the app's quality names to encoder options."""

    id: str
    label: str
    family: str
    containers: tuple[str, ...]
    quality: dict[str, dict[str, str]]
    hardware: bool = False

    def format_for(self, pix_fmt: str) -> str:
        """AMD's encoder takes 10-bit video only in this packed layout. The samples are the same."""
        return "p010le" if self.id == "hevc_amf" and pix_fmt == "yuv420p10le" else pix_fmt


KEEP = "copy"  # Instead of an encoder: the pictures stay as they are.
QUALITIES = ("smaller", "high", "very_high", "lossless")
QUALITY_LABELS = {
    "smaller": "Smaller file",
    "high": "High quality",
    "very_high": "Very high quality",
    "lossless": "Lossless (very large)",
}
_ALL = (".mp4", ".mkv", ".mov")


def _amf(cq: tuple[int, int, int]) -> dict[str, dict[str, str]]:
    return {
        name: {"rc": "cqp", "quality": "quality", "qp_i": str(q), "qp_p": str(q), "qp_b": str(q + 1)}
        for name, q in zip(QUALITIES, cq, strict=False)
    }


ENCODERS = [
    Encoder("libx264", "H.264 (plays everywhere)", "h264", _ALL, {
        "smaller": {"crf": "21", "preset": "medium"},
        "high": {"crf": "16", "preset": "medium"},
        "very_high": {"crf": "11", "preset": "slow"},
        "lossless": {"qp": "0", "preset": "fast"},
    }),
    Encoder("libx265", "H.265 / HEVC (smaller, 10-bit and HDR)", "hevc", _ALL, {
        "smaller": {"crf": "23", "preset": "medium"},
        "high": {"crf": "17", "preset": "medium"},
        "very_high": {"crf": "12", "preset": "medium"},
        "lossless": {"x265-params": "lossless=1", "preset": "fast"},
    }),
    Encoder("libsvtav1", "AV1 (smallest, newer devices)", "av1", (*_ALL, ".webm"), {
        "smaller": {"crf": "30", "preset": "7"},
        "high": {"crf": "20", "preset": "6"},
        "very_high": {"crf": "12", "preset": "5"},
    }),
    Encoder("libvpx-vp9", "VP9 (WebM)", "vp9", (".webm", ".mkv", ".mp4"), {
        "smaller": {"crf": "30", "b": "0", "row-mt": "1", "cpu-used": "3"},
        "high": {"crf": "20", "b": "0", "row-mt": "1", "cpu-used": "3"},
        "very_high": {"crf": "12", "b": "0", "row-mt": "1", "cpu-used": "2"},
        "lossless": {"lossless": "1", "row-mt": "1", "cpu-used": "3"},
    }),
    Encoder("ffv1", "FFV1 (lossless, for further editing)", "ffv1", (".mkv",), {
        "lossless": {"level": "3", "slices": "16", "slicecrc": "1"},
    }),
    Encoder("h264_amf", "H.264 on the AMD GPU (fast)", "h264", _ALL, _amf((24, 19, 14)), True),
    Encoder("hevc_amf", "H.265 on the AMD GPU (fast)", "hevc", _ALL, _amf((26, 21, 16)), True),
]


def encoder(encoder_id: str) -> Encoder:
    for e in ENCODERS:
        if e.id == encoder_id:
            return e
    raise MediaError(f"Unknown encoder: {encoder_id}")


@lru_cache(maxsize=64)
def supports(encoder_id: str, pix_fmt: str, size: tuple[int, int] = (1280, 720)) -> bool:
    """True when this encoder really works on this machine for this kind of video, tested by encoding.

    ``size`` matters for hardware encoders, which have a smallest and largest picture.
    """
    try:
        e = encoder(encoder_id)
        pix_fmt = e.format_for(pix_fmt)
        width, height = size if e.hardware else (320, 240)
        codec = av.Codec(encoder_id, "w")
        if codec.video_formats and pix_fmt not in {f.name for f in codec.video_formats}:
            return False
        ctx = av.CodecContext.create(codec, "w")
        ctx.width, ctx.height, ctx.pix_fmt = width, height, pix_fmt
        ctx.time_base, ctx.framerate = Fraction(1, 25), Fraction(25)
        packets = []
        for i in range(3):
            frame = av.VideoFrame(width, height, pix_fmt)
            for p in frame.planes:
                p.update(bytes(p.buffer_size))
            frame.pts, frame.time_base = i, Fraction(1, 25)
            packets += ctx.encode(frame)
        packets += ctx.encode(None)
        return any(p.size for p in packets)
    except (av.FFmpegError, ValueError, OSError) as exc:
        log.info("Encoder %s unavailable for %s: %s", encoder_id, pix_fmt, exc)
        return False


def default_encoder(info: MediaInfo, pix_fmt: str, suffix: str = "") -> Encoder:
    """Stay with the source's codec when possible, so the export behaves like the original."""
    family = {"h264": "h264", "hevc": "hevc", "av1": "av1", "libdav1d": "av1", "vp9": "vp9"}.get(info.codec, "")
    software = [e for e in ENCODERS if not e.hardware]
    ranked = sorted(software, key=lambda e: e.family != family)
    if info.hdr or info.bit_depth > 8:
        ranked = sorted(software, key=lambda e: (e.family != family, e.family != "hevc"))
    for e in ranked:
        if (not suffix or suffix in e.containers) and supports(e.id, pix_fmt):
            return e
    raise MediaError(f"No available encoder can write {pix_fmt} video to {suffix or 'this format'}.")


def default_suffix(info: MediaInfo) -> str:
    suffix = Path(info.path).suffix.lower()
    if suffix in (".mp4", ".mkv", ".mov", ".webm"):
        return suffix
    return ".mp4" if suffix == ".m4v" else ".mkv"


# What each container can carry when tracks are copied without re-encoding.
_MP4_AUDIO = {"aac", "ac3", "eac3", "mp3", "mp3float", "mp2", "alac", "flac", "opus", "libopus", "dca"}
_WEBM_AUDIO = {"opus", "libopus", "vorbis", "libvorbis"}


def can_copy(track_kind: str, codec: str, suffix: str) -> bool:
    if track_kind == "audio":
        if suffix == ".mp4":
            return codec in _MP4_AUDIO
        if suffix == ".mov":
            return codec in _MP4_AUDIO - {"opus", "libopus", "flac"} or codec.startswith("pcm_")
        return codec in _WEBM_AUDIO if suffix == ".webm" else True
    if track_kind == "subtitle":
        if suffix in (".mp4", ".mov"):
            return codec in ("mov_text", "tx3g")
        return codec == "webvtt" if suffix == ".webm" else codec not in ("mov_text", "tx3g")
    return False


class _Rational(ctypes.Structure):
    _fields_ = [("num", ctypes.c_int), ("den", ctypes.c_int)]


class _Mastering(ctypes.Structure):
    """AVMasteringDisplayMetadata: primaries in R, G, B order, then white point, then luminance."""

    _fields_ = [("primaries", _Rational * 2 * 3), ("white", _Rational * 2), ("min_luma", _Rational),
                ("max_luma", _Rational), ("has_primaries", ctypes.c_int), ("has_luminance", ctypes.c_int)]


def hdr10_params(frame: av.VideoFrame) -> str:
    """The source's static HDR10 metadata, written the way x265 wants it."""
    out = []
    for item in frame.side_data:
        name = str(getattr(item.type, "name", item.type))
        raw = bytes(item)
        if "MASTERING_DISPLAY" in name and len(raw) >= ctypes.sizeof(_Mastering):
            m = _Mastering.from_buffer_copy(raw)
            if m.has_primaries and m.has_luminance:
                def units(q: _Rational, scale: int) -> int:
                    return round(q.num * scale / q.den) if q.den else 0

                r, g, b = ([units(c, 50000) for c in p] for p in m.primaries)
                w = [units(c, 50000) for c in m.white]
                lum = units(m.max_luma, 10000), units(m.min_luma, 10000)
                out.append("master-display=G({},{})B({},{})R({},{})WP({},{})L({},{})".format(*g, *b, *r, *w, *lum))
        elif "CONTENT_LIGHT" in name and len(raw) >= 8:
            cll, fall = (int.from_bytes(raw[i : i + 4], "little") for i in (0, 4))
            out.append(f"max-cll={cll},{fall}")
    if out:
        out.insert(0, "hdr10=1:repeat-headers=1")
    return ":".join(out)


def to_p010(frame: av.VideoFrame) -> av.VideoFrame:
    """The same 10-bit samples in the layout GPU encoders want: high bits first, colour planes interleaved."""
    y, u, v = planes(frame)
    out = av.VideoFrame(frame.width, frame.height, "p010le")
    luma, chroma = (np.frombuffer(p, np.uint16).reshape(p.height, -1) for p in out.planes)
    luma[:, : y.shape[1]] = y << 6
    chroma[:, 0 : 2 * u.shape[1] : 2] = u << 6
    chroma[:, 1 : 2 * v.shape[1] : 2] = v << 6
    out.pts, out.time_base = frame.pts, frame.time_base
    out.colorspace, out.color_range = frame.colorspace, frame.color_range
    return out


#: Codecs that MP4 and MOV can hold. MKV takes everything.
_VIDEO = {".mp4": {"h264", "hevc", "av1", "libdav1d", "vp9", "mpeg4", "mpeg2video"},
          ".mov": {"h264", "hevc", "prores", "mpeg4", "mpeg2video", "mjpeg", "dnxhd"},
          ".webm": {"vp8", "vp9", "av1", "libdav1d"}}


def can_keep(info: MediaInfo, suffix: str) -> bool:
    """Whether the pictures themselves can be copied to this kind of file, without encoding them again."""
    return suffix == ".mkv" or info.codec in _VIDEO.get(suffix, ())


class VideoWriter:
    """Writes the new video track and copies the rest from the source container.

    With a ``cut`` (see cut.py) all times are counted from its beginning, and sound that cannot be copied gets a new
    track in ``encoded``. ``encoder_id`` may be ``copy``, which keeps the pictures as they are. ``first`` is then not
    needed."""

    def __init__(self, path: Path, source: av.container.InputContainer, info: MediaInfo, first: av.VideoFrame | None,
                 encoder_id: str, quality: str, *, keep_subtitles: bool = True, container_format: str = "",
                 cut: cutting.Cut | None = None) -> None:
        self.notes: list[str] = []
        self.cut = cut
        enc = encoder(encoder_id) if encoder_id != KEEP else None
        suffix = path.suffix.lower()
        if enc is None:
            if not can_keep(info, suffix):
                raise MediaError(f"{suffix} cannot hold this video without encoding it again.", "Export as MKV.")
        elif suffix not in enc.containers:
            raise MediaError(f"{enc.label} cannot be saved as {suffix}.", f"Use {' or '.join(enc.containers)}.")
        elif quality not in enc.quality:
            raise MediaError(f"{enc.label} has no “{QUALITY_LABELS.get(quality, quality)}” setting.")
        fmt = {".mp4": "mp4", ".mov": "mov", ".mkv": "matroska", ".webm": "webm"}[suffix]
        muxer = {"movflags": "+faststart+use_metadata_tags"} if suffix in (".mp4", ".mov") else {}
        guard.check(path)
        self.container = av.open(str(path), "w", format=container_format or fmt, options=muxer)
        try:
            self._open(source, info, first, enc, quality, suffix, keep_subtitles)
        except Exception:
            self.container.close()
            raise

    def _open(self, source, info, first, enc, quality, suffix, keep_subtitles) -> None:
        src = source.streams[info.video_stream]
        if enc is None:
            self.video = self.container.add_stream_from_template(src)
            if info.rotation:
                self.video.set_display_rotation(info.rotation)
        else:
            self.video = self._encoder(src, info, first, enc, quality, suffix)
        for key, value in src.metadata.items():
            if key.lower() in ("language", "title", "handler_name"):
                self.video.metadata[key] = value
        self._others(source, info, suffix, keep_subtitles)
        try:
            self.container.start_encoding()
        except (av.FFmpegError, ValueError) as exc:
            raise MediaError("The export could not be started with these settings.",
                             f"Try another format or codec.\n\nDetails: {exc}") from exc

    def _encoder(self, src, info, first, enc, quality, suffix):
        options = dict(enc.quality[quality])
        if enc.id == "libx265":
            extra = ["log-level=error"]
            if info.color_trc == 16 and (hdr := hdr10_params(first)):
                extra.append(hdr)
            options["x265-params"] = ":".join(filter(None, [options.get("x265-params", ""), *extra]))
        elif info.color_trc == 16 and hdr10_params(first):
            self.notes.append("The video stays HDR, but this encoder drops its brightness hints (HDR10 metadata), so "
                              "some screens may show it slightly differently. “H.265 / HEVC” keeps them.")
        if enc.id == "libsvtav1":
            options.setdefault("svtav1-params", "tune=0")

        rate = src.average_rate or src.guessed_rate or Fraction(25)
        out = self.container.add_stream(enc.id, rate=Fraction(rate), options=options)
        ctx = out.codec_context
        self.pix_fmt = enc.format_for(first.format.name.replace("yuvj", "yuv"))
        ctx.width, ctx.height, ctx.pix_fmt = info.width, info.height, self.pix_fmt
        ctx.time_base = out.time_base = src.time_base
        ctx.sample_aspect_ratio = Fraction(*info.sar)
        ctx.colorspace, ctx.color_range = info.colorspace, info.color_range or (2 if "yuvj" in info.pix_fmt else 0)
        ctx.color_primaries, ctx.color_trc = info.color_primaries, info.color_trc
        if enc.family == "hevc" and suffix in (".mp4", ".mov"):
            ctx.codec_tag = "hvc1"  # Without this Apple players refuse the file.
        if info.rotation:
            out.set_display_rotation(info.rotation)
        return out

    def _others(self, source, info, suffix, keep_subtitles) -> None:
        self.copied: dict[int, object] = {}
        self.encoded: dict[int, object] = {}
        self.order: list[tuple[str, int]] = []  # Kind and source of every track after the video.
        plans = {p.track.index: p for p in self.cut.sounds} if self.cut else {}
        clean = cutting.tags if self.cut else dict
        for track in [*info.audio, *info.subtitles]:
            if track.kind == "subtitle" and not keep_subtitles:
                continue
            what = "Audio" if track.kind == "audio" else "Subtitle"
            plan = plans.get(track.index)
            if plan and plan.how in ("exact", "encode"):
                new = self.container.add_stream(plan.encoder, rate=plan.rate, layout=plan.layout)
                if plan.bit_rate:
                    new.codec_context.bit_rate = plan.bit_rate
                new.metadata.update(clean(source.streams[track.index].metadata))
                new.disposition = source.streams[track.index].disposition
                self.encoded[track.index] = new
                self.order.append((track.kind, track.index))
                continue
            if not can_copy(track.kind, track.codec, suffix):
                self.notes.append(f"{what} track ({track.label()}) cannot be stored in {suffix} without converting "
                                  "it, so it was left out. Export as MKV to keep it.")
                continue
            s = source.streams[track.index]
            copy = self.container.add_stream_from_template(s)
            copy.metadata.update(clean(s.metadata))
            copy.disposition = s.disposition
            self.copied[track.index] = copy
            self.order.append((track.kind, track.index))
        if info.other:
            self.notes.append(f"{len(info.other)} extra data track(s) (such as camera data or fonts) were not kept.")

        for key, value in clean(source.metadata).items():
            if key not in ("major_brand", "minor_version", "compatible_brands", "encoder"):
                self.container.metadata[key] = value
        chapters = source.chapters()
        if self.cut:
            chapters = cutting.chapters(chapters, self.cut.begin, self.cut.end)
        if chapters:
            self.container.set_chapters(chapters)
        self.chapters = len(chapters)

    def write(self, frame: av.VideoFrame) -> None:
        if self.pix_fmt == "p010le" and frame.format.name != "p010le":
            frame = to_p010(frame)
        frame.pict_type = 0  # Let the encoder choose; otherwise it copies the source's frame types.
        for packet in self.video.encode(frame):
            self.container.mux(packet)

    def write_sound(self, packet: av.Packet) -> None:
        """A packet that was encoded for one of the ``encoded`` tracks."""
        self.container.mux(packet)

    def copy_picture(self, packet: av.Packet) -> None:
        packet.stream = self.video
        self.container.mux(packet)

    def copy(self, packet: av.Packet) -> int:
        """Returns how many packets were written: 1, or 0 for a track that is not kept."""
        out = self.copied.get(packet.stream_index)
        if out is None or packet.dts is None:
            return 0
        packet.stream = out
        self.container.mux(packet)
        return 1

    def close(self, *, flush: bool = True) -> None:
        try:
            if flush and self.video.codec_context is not None and self.video.codec_context.is_encoder:
                for packet in self.video.encode(None):
                    self.container.mux(packet)
        finally:
            self.container.close()
