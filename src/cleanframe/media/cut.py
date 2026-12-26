"""Taking a part out of a video: which sound can be copied, which has to be encoded again, and what happens to subtitles
and chapters. Pictures are always encoded, so they can begin and end anywhere.

A range is ``[start, stop)`` in frames: ``start`` is the first picture of the export, ``stop`` the first one that is not
in it any more. It begins when the first picture appears and ends when the last one has had its time.

Sound is stored in packets of 20 to 40 ms which cannot be divided, and with most formats a packet needs the one before
it to be decoded properly. So:

* A track that does not have to be cut at its beginning is copied. At its end, the last packet may go on for the rest
  of its few milliseconds after the last picture.
* A track that is cut at its beginning is decoded, cut to the exact sample and encoded again. With formats that lose
  nothing, this loses nothing. With the others it uses a high data rate, and the export says so.

Beginning up to 40 ms early would be the alternative, or asking the player to skip the first milliseconds, which many do
not do. Either would be a sound that is off, on some computers, without a word.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from dataclasses import dataclass, field
from fractions import Fraction
from functools import lru_cache

import av
import numpy as np
from av.stream import Discard

from .probe import FrameIndex, MediaInfo, TrackInfo, open_input
from .sound import SoundReader

log = logging.getLogger(__name__)
LEAD_IN = 0.1  # Seconds of a track before the first picture that count as its codec's run-up, not as cut off.
NEAR = 0.0005
LOSSLESS = {"flac", "alac", "truehd", "mlp", "wavpack", "tta"}
NAMES = {"aac": "AAC", "ac3": "AC-3", "eac3": "E-AC-3", "libopus": "Opus", "libmp3lame": "MP3", "flac": "FLAC",
         "alac": "ALAC"}
SAME = {"aac": "aac", "ac3": "ac3", "eac3": "eac3", "mp3": "libmp3lame", "mp3float": "libmp3lame", "opus": "libopus",
        "libopus": "libopus", "vorbis": "libopus", "libvorbis": "libopus", "flac": "flac", "alac": "alac",
        "truehd": "flac", "mlp": "flac", "wavpack": "flac", "tta": "flac", "dca": "ac3", "dts": "ac3"}
FALLBACK = {".mp4": ("aac",), ".mov": ("aac",), ".mkv": ("flac", "aac"), ".webm": ("libopus",)}
SCAN = 2 << 30  # Bytes that may be read to find a subtitle that began long before the range.
LOOK_BACK = 600.0  # Seconds, if it would be more than that.
STATISTICS = ("DURATION", "NUMBER_OF_", "BPS", "_STATISTICS", "SOURCE_ID", "TIMECODE")


@dataclass(frozen=True)
class Sound:
    """What happens to one sound track."""

    track: TrackInfo
    how: str  # "copy", "exact" (cut without loss), "encode" or "drop".
    encoder: str = ""
    rate: int = 0
    layout: str = ""
    bit_rate: int = 0

    def text(self) -> str:
        name = NAMES.get(self.encoder, self.encoder.upper().replace("_", " "))
        return {"copy": "copied unchanged", "exact": f"cut to the sample and stored as {name}, without loss",
                "encode": f"cut to the sample and encoded again as {name}"
                          + (f", {self.bit_rate // 1000} kbit/s" if self.bit_rate else ""),
                "drop": "left out"}[self.how]


@dataclass
class Cut:
    start: int
    stop: int
    first_pts: int
    begin: float  # In the file's own time, seconds.
    end: float
    sounds: list[Sound] = field(default_factory=list)

    @property
    def seconds(self) -> float:
        return self.end - self.begin


@dataclass(frozen=True)
class Facts:
    begin: float | None
    end: float | None
    rate: int
    layout: str
    channels: int
    bit_rate: int
    raw_bits: int


@lru_cache(maxsize=8)
def _facts(path: str, _version: int, tracks: tuple[int, ...]) -> dict[int, Facts]:
    out = {}
    with open_input(path) as file:
        for number in tracks:
            s = file.streams[number]
            c, tb = s.codec_context, s.time_base
            begin = None if s.start_time is None else float(s.start_time * tb)
            out[number] = Facts(begin, None if begin is None or not s.duration else begin + float(s.duration * tb),
                                c.sample_rate or 48000, c.layout.name, c.layout.nb_channels, c.bit_rate or 0,
                                c.format.bits if c.format else 16)
    return out


def _wanted_rate(encoder: str, facts: Facts) -> int:
    """Bits for each second. More than the source had, because encoding a second time costs a little."""
    n, had = facts.channels, facts.bit_rate
    if encoder == "aac":
        return min(max(had * 5 // 4, 96_000 * max(1, n)), 288_000 * n * facts.rate // 48000)
    if encoder in ("ac3", "eac3"):
        steps = (192_000, 256_000, 320_000, 384_000, 448_000, 512_000, 640_000)
        return next((r for r in steps if r >= max(had, 128_000 * n)), steps[-1])
    if encoder == "libopus":
        return min(max(had * 5 // 4, 80_000 * n), 255_000 * n, 510_000 if n <= 2 else 1_500_000)
    if encoder == "libmp3lame":
        return 320_000 if facts.rate >= 32000 else 160_000
    return 0


@lru_cache(maxsize=128)
def _works(encoder: str, rate: int, layout: str) -> bool:
    try:
        _context(encoder, rate, layout, 0).open()
    except (av.FFmpegError, ValueError):
        return False
    return True


def _context(encoder: str, rate: int, layout: str, bit_rate: int):
    ctx = av.CodecContext.create(encoder, "w")
    ctx.sample_rate, ctx.layout, ctx.format = rate, layout, _format(encoder)
    ctx.time_base = Fraction(1, rate)
    if bit_rate:
        ctx.bit_rate = bit_rate
    return ctx


def _format(encoder: str, bits: int = 32) -> str:
    offered = [f.name for f in av.Codec(encoder, "w").audio_formats or ()]
    if bits <= 16 and (few := next((f for f in ("s16", "s16p") if f in offered), None)):
        return few
    return next((f for f in ("fltp", "flt", "s32", "s32p", "s16", "s16p") if f in offered), offered[0])


def _encoded(track: TrackInfo, facts: Facts, suffix: str) -> Sound:
    """The nearest thing to the source's own format that can be written here."""
    from .writer import can_copy

    first = track.codec if track.codec.startswith("pcm_") else SAME.get(track.codec)
    lossless = track.codec in LOSSLESS or track.codec.startswith("pcm_")
    choices = [first, *(("flac",) if lossless else ()), *FALLBACK[suffix]]
    for encoder in dict.fromkeys(c for c in choices if c):
        if not can_copy("audio", {"libmp3lame": "mp3"}.get(encoder, encoder), suffix):
            continue
        rate = 48000 if encoder == "libopus" else facts.rate
        for layout in dict.fromkeys((facts.layout, facts.layout.replace("(side)", ""), {6: "5.1", 2: "stereo"}.get(
                facts.channels, "stereo"), "stereo")):
            if _works(encoder, rate, layout):
                kept = lossless and (encoder in LOSSLESS or encoder.startswith("pcm_")) and layout == facts.layout
                return Sound(track, "exact" if kept else "encode", encoder, rate, layout,
                             0 if kept else _wanted_rate(encoder, facts))
    return Sound(track, "drop")


def sounds(info: MediaInfo, index: FrameIndex, start: int, stop: int, suffix: str) -> list[Sound]:
    """What a range export does with each sound track."""
    from .writer import can_copy

    if not info.audio:
        return []
    facts = _facts(info.path, info.mtime_ns, tuple(t.index for t in info.audio))
    origin = float(int(index.pts[0]) * index.time_base)
    begin = origin + index.time(start)
    out = []
    for track in info.audio:
        f = facts[track.index]
        cut = f.begin is None or f.begin < begin - (LEAD_IN if start == 0 else NEAR)
        if not cut and can_copy("audio", track.codec, suffix):
            out.append(Sound(track, "copy"))
        else:
            out.append(_encoded(track, f, suffix))
    return out


def make_cut(info: MediaInfo, index: FrameIndex, start: int, stop: int, suffix: str) -> Cut:
    if not 0 <= start < stop <= len(index):
        raise ValueError(f"There is no range from {start} to {stop} in {len(index)} frames")
    origin = float(int(index.pts[0]) * index.time_base)
    return Cut(start, stop, int(index.pts[start]), origin + index.time(start), origin + index.time(stop),
               sounds(info, index, start, stop, suffix))


def chapters(found: list[dict], begin: float, end: float) -> list[dict]:
    """Those that touch the range, cut to it and counted from its beginning."""
    out = []
    for c in found:
        tb = Fraction(c["time_base"])
        a, b = max(float(c["start"] * tb), begin), min(float(c["end"] * tb), end)
        if b - a > NEAR:
            out.append({**c, "id": len(out), "start": round((a - begin) / tb), "end": round((b - begin) / tb)})
    return out


def shown(packet: av.Packet, codec: str) -> bool:
    """Whether a subtitle packet shows something. Some only end what was there."""
    if codec in ("mov_text", "tx3g"):
        return packet.size > 2
    if codec in ("hdmv_pgs_subtitle", "pgssub"):
        return _pgs(packet)[0]
    return packet.size > 0


def _pgs(packet: av.Packet) -> tuple[bool, bool]:
    """Whether a Blu-ray subtitle shows something, and whether it can be shown without the ones before it."""
    raw = bytes(packet)
    if len(raw) >= 14 and raw[0] == 0x16:
        return raw[13] > 0, raw[10] != 0
    return True, False


class Encoded:
    """One sound track, decoded, cut and encoded again. Hands out packets up to a moment."""

    def __init__(self, info: MediaInfo, index: FrameIndex, cut: Cut, plan: Sound, stream) -> None:
        self.stream, self.plan = stream, plan
        self.reader = SoundReader(info, index, plan.track.index, 0, 0)
        rate = self.reader.rate
        self.first = round(index.time(cut.start) * rate)
        self.stop = round(index.time(cut.stop) * rate)
        self._source = self._frames(rate)
        self._packets = self._encode()
        self.time = 0.0  # What has been handed out, in seconds.
        self.written = 0

    def _frames(self, rate: int) -> Iterator[av.AudioFrame]:
        ctx = self.stream.codec_context
        size = ctx.frame_size or 1024
        tool = av.AudioResampler(ctx.format.name, ctx.layout.name, ctx.sample_rate, frame_size=size)
        at = 0
        for samples in self.reader.read(self.first, self.stop):
            frame = av.AudioFrame.from_ndarray(np.ascontiguousarray(samples).reshape(1, -1), self.reader.form,
                                               self.reader.layout_name)
            frame.sample_rate, frame.pts, frame.time_base = rate, at, Fraction(1, rate)
            at += len(samples)
            yield from tool.resample(frame)
        yield from tool.resample(None)

    def _encode(self) -> Iterator[av.Packet]:
        n, rate = 0, self.stream.codec_context.sample_rate
        for frame in self._source:
            frame.pts, frame.time_base = n, Fraction(1, rate)
            n += frame.samples
            yield from self.stream.encode(frame)
        yield from self.stream.encode(None)

    def until(self, seconds: float) -> Iterator[av.Packet]:
        while self.time <= seconds:
            packet = next(self._packets, None)
            if packet is None:
                self.time = float("inf")
                return
            if packet.pts is not None:
                self.time = float(packet.pts * packet.time_base)
            self.written += packet.size > 0  # FLAC ends with one that only has numbers about the whole track.
            yield packet

    def close(self) -> None:
        self.reader.close()


class Copied:
    """Packets of the tracks that are copied, with their times counted from the beginning of the range."""

    def __init__(self, info: MediaInfo, cut: Cut, tracks: dict[int, str]) -> None:
        """``tracks``: the numbers of the streams, and their kind."""
        self.cut, self.tracks = cut, tracks
        self.codecs = {t.index: t.codec for t in [*info.audio, *info.subtitles]}
        self.notes: list[str] = []
        self.file = open_input(info.path)
        self._waiting: av.Packet | None = None
        self._last: dict[int, av.Packet] = {}  # Blu-ray subtitles before the range.
        for s in self.file.streams:
            if s.index not in tracks:
                s.discard = Discard.all
        self._seek(info)
        self._packets = self._read()

    def _seek(self, info: MediaInfo) -> None:
        begin = self.cut.begin
        if "subtitle" in self.tracks.values():
            share = begin / max(begin, (self.file.duration or 0) / av.time_base, 1e-3)
            # Subtitles say when they begin, not when they are still on. So look from the start of the file if that is
            # quick, which it is where other tracks are not read.
            begin = 0.0 if "matroska" not in info.container or share * info.size_bytes < SCAN else begin - LOOK_BACK
        if begin > 0:
            self.file.seek(int((begin - 1) * av.time_base), backward=True)

    def _read(self) -> Iterator[tuple[float, av.Packet]]:
        """(when it is due, packet). Only what belongs to the range."""
        cut, over = self.cut, set()
        streams = [self.file.streams[n] for n in self.tracks]
        if not streams:
            return
        for packet in self.file.demux(streams):
            n = packet.stream_index
            if not packet.size or packet.pts is None or packet.dts is None or packet.stream.index != n or n in over:
                continue
            tb = packet.time_base
            begin = float(packet.pts * tb)
            if begin >= cut.end - NEAR:
                over.add(n)
                if len(over) == len(streams):
                    return
                continue
            if self.tracks[n] == "audio":
                shift = round(cut.begin / tb)
                packet.pts, packet.dts = packet.pts - shift, packet.dts - shift
                yield begin - cut.begin, packet
            elif made := self._subtitle(packet, begin, tb):
                yield made

    def _subtitle(self, packet: av.Packet, begin: float, tb: Fraction) -> tuple[float, av.Packet] | None:
        cut, n = self.cut, packet.stream_index
        long = float((packet.duration or 0) * tb)
        blu_ray = self.codecs[n] in ("hdmv_pgs_subtitle", "pgssub")
        if blu_ray and begin <= cut.begin:  # Shown until the next one, so the last of them may still be on.
            self._last[n] = packet
            return None
        if not blu_ray and not shown(packet, self.codecs[n]):
            return None
        end = min(begin + long, cut.end) if long else 0.0
        if long and end <= cut.begin + NEAR or not long and not blu_ray and begin < cut.begin:
            return None
        new = max(begin, cut.begin) - cut.begin
        packet.pts = packet.dts = round(new / tb)
        if long:
            packet.duration = max(1, round((end - cut.begin) / tb) - packet.pts)
        return new, packet

    def before(self) -> Iterator[av.Packet]:
        """What was already on screen when the range begins. Known once the first packet of the range was read."""
        for packet in self._last.values():
            visible, alone = _pgs(packet)
            if visible and alone:
                packet.pts = packet.dts = 0
                packet.duration = 0
                yield packet
            elif visible:
                self.notes.append("A picture subtitle that was already on screen at the start could not be kept.")
        self._last.clear()

    def until(self, seconds: float) -> Iterator[av.Packet]:
        while True:
            if self._waiting is None:
                self._waiting = next(self._packets, None)
                yield from self.before()
                if self._waiting is None:
                    return
            due, packet = self._waiting
            if due > seconds:
                return
            self._waiting = None
            yield packet

    def close(self) -> None:
        self.file.close()


def tags(metadata: dict) -> dict:
    """Without the numbers that some programs note about the whole track."""
    return {k: v for k, v in metadata.items() if not k.upper().startswith(STATISTICS)}


# -- checking
def _loudness(info: MediaInfo, index: FrameIndex, track: int, begin: float, seconds: float) -> np.ndarray:
    """Samples as one channel at 8 kHz, counted from the first picture."""
    reader = SoundReader(info, index, track, 8000, 1)
    try:
        return np.concatenate(list(reader.read(round(begin * 8000), round((begin + seconds) * 8000))))[:, 0]
    finally:
        reader.close()


def apart(source: tuple, new: tuple, start: float, seconds: float) -> list[float]:
    """How many seconds later the sound of a new file is than in the source, at up to three places that can be heard.

    ``source`` and ``new``: info, index and number of the track. ``start``: where the new file begins in the source."""
    size, reach, out = min(1.5, seconds), 0.25, []
    places = {0.0, max(0.0, seconds / 2 - size / 2), max(0.0, seconds - size)}
    for at in sorted(places):
        a = _loudness(*source, start + at, size)
        b = _loudness(*new, at, size)
        if np.abs(a).max(initial=0) < 0.003 or np.abs(b).max(initial=0) < 0.003:
            continue  # Silence fits anywhere.
        n = 1 << int(np.ceil(np.log2(2 * len(a))))
        like = np.fft.irfft(np.fft.rfft(b, n) * np.conj(np.fft.rfft(a, n)), n)
        most = round(reach * 8000)
        near = np.concatenate([like[-most:], like[: most + 1]])
        # A steady tone fits at many places. Of those that fit about as well, the nearest one counts.
        good = np.flatnonzero(near >= near.max() * 0.985)
        out.append(float(good[np.argmin(np.abs(good - most))] - most) / 8000)
    return out


def silent(info: MediaInfo, index: FrameIndex, track: int, begin: float, seconds: float) -> bool:
    pieces = np.linspace(0, max(0.0, seconds - 1), 5) if seconds > 5 else [0.0]
    return all(np.abs(_loudness(info, index, track, begin + at, min(seconds, 1.0 if len(pieces) > 1 else seconds))
                      ).max(initial=0) < 0.003 for at in pieces)


__all__ = ["Copied", "Cut", "Encoded", "Sound", "apart", "chapters", "make_cut", "shown", "silent", "sounds", "tags"]
