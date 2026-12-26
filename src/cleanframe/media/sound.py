"""Decoding one sound track, with every sample at its place on the video's timeline. Reads only, and knows no device.

Position ``n`` is ``n / rate`` seconds after the first picture, whatever the file's own times start with. Sound that
begins later, stops earlier or has holes is filled up with silence, so that positions always fit.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from fractions import Fraction

import av
import numpy as np
from av.stream import Discard

from .probe import FrameIndex, MediaInfo, open_input

log = logging.getLogger(__name__)
JUMP = 0.02  # Seconds. Times in files are rounded, some to whole milliseconds. Only more than this is a real gap.
LEAD = (0.25, 2.0, 15.0)  # Seconds to begin before the place that is looked for. Some codecs need a run-up.
PIECE = 4800  # The longest silence handed out in one go.
KINDS = {"u8": np.uint8, "s16": np.int16, "s32": np.int32, "s64": np.int64, "flt": np.float32, "dbl": np.float64,
         "fltp": np.float32}
SPEEDS = (0.5, 2.0)  # Between these, ``atempo`` changes the speed and keeps the pitch.


def limit(samples: np.ndarray) -> np.ndarray:
    """Soften what is louder than full. Mixing six channels into two can reach more than twice of it, and lowering
    everything for those moments would make speech hard to hear."""
    size = np.abs(samples)
    if not len(samples) or size.max() <= 0.9:
        return samples
    soft = 0.9 + 0.1 * np.tanh((size - 0.9) / 0.1)
    return np.where(size > 0.9, np.copysign(soft, samples), samples).astype(np.float32)


class SoundReader:
    """One track as stereo at ``rate``. Or with ``channels=0`` exactly as it is in the file, sample by sample, with the
    names of its format and channels in ``form`` and ``layout_name``. Belongs to one thread."""

    def __init__(self, info: MediaInfo, index: FrameIndex, track: int, rate: int = 0, channels: int = 2) -> None:
        self.container = open_input(info.path)
        self._only(track)
        self.origin = float(int(index.pts[0]) * Fraction(index.time_base))
        self.rate = rate or self.stream.codec_context.sample_rate or 48000
        ctx = self.stream.codec_context
        self.exact = channels == 0
        self.layout_name = "stereo" if channels == 2 else "mono" if channels == 1 else ctx.layout.name
        self.form = av.AudioFormat(ctx.format.name).packed.name if self.exact else "fltp"
        self.wide = ctx.layout.nb_channels if self.exact else channels
        self.damaged = 0  # Packets that could not be decoded.

    def _only(self, track: int) -> None:
        """Most of a file is pictures. Where the format allows it, they are not even read."""
        self.stream = self.container.streams[track]
        for other in self.container.streams:
            if other.index != track:
                other.discard = Discard.all

    def close(self) -> None:
        self.container.close()

    def _seek(self, seconds: float, lead: float) -> bool:
        """False if this begins at the very start of the file."""
        at = self.origin + seconds - lead
        first = self.stream.start_time
        if at <= (float(first * self.stream.time_base) if first is not None else 0.0):
            self.container.seek(-(1 << 62) if first is None else min(0, first), stream=self.stream, backward=True)
            return False
        self.container.seek(int(at / self.stream.time_base), stream=self.stream, backward=True)
        return True

    def _frames(self) -> Iterator[av.AudioFrame]:
        for packet in self.container.demux(self.stream):
            try:
                yield from packet.decode()
            except av.FFmpegError:
                self.damaged += 1

    def segments(self, start: float) -> Iterator[tuple[int, np.ndarray]]:
        """Position and samples of what is really in the file, from ``start`` seconds or a little earlier."""
        for lead in LEAD:
            try:
                inside = self._seek(start, lead)
            except av.FFmpegError:  # Not every file can be searched. Then it is read from the beginning.
                self.container.close()
                self.container = open_input(self.container.name)
                self._only(self.stream.index)
                inside = False
            first = next(frames := self._frames(), None)
            if first is None or not inside or first.time is None or first.time - self.origin <= start - 0.1:
                break
        if first is not None:
            yield from self._placed(first, frames)

    def _placed(self, frame, frames) -> Iterator[tuple[int, np.ndarray]]:
        shape = tool = None
        due = place = 0
        while frame is not None:
            seconds = due if frame.time is None else frame.time - self.origin
            kind = frame.format.name, frame.layout.name, frame.sample_rate
            if kind != shape or abs(seconds - due) > JUMP:
                if tool:
                    for made in tool.resample(None):
                        yield place, self._array(made)
                        place += made.samples
                shape, due, place = kind, seconds, round(seconds * self.rate)
                tool = av.AudioResampler(self.form, self.layout_name, self.rate)
            due += frame.samples / frame.sample_rate
            frame.pts = None  # The resampler only has to count. Rounded times would make it insert or drop samples.
            for made in tool.resample(frame):
                yield place, self._array(made)
                place += made.samples
            frame = next(frames, None)
        if tool:
            for made in tool.resample(None):
                yield place, self._array(made)
                place += made.samples

    def _array(self, frame: av.AudioFrame) -> np.ndarray:
        if self.exact:
            return frame.to_ndarray().reshape(-1, self.wide)
        return limit(np.nan_to_num(frame.to_ndarray().T.astype(np.float32, copy=False)))

    def read(self, start: int, stop: int) -> Iterator[np.ndarray]:
        """All positions from ``start`` to ``stop`` without a gap, in pieces of any length."""
        at = start
        silence = np.full((PIECE, self.wide), 128 if self.form == "u8" else 0, KINDS[self.form])
        for place, samples in self.segments(start / self.rate):
            if place + len(samples) <= at:
                continue
            while at < min(place, stop):
                n = min(PIECE, min(place, stop) - at)
                yield silence[:n]
                at += n
            if at >= stop:
                return
            part = samples[at - place : stop - place]
            yield part
            at += len(part)
            if at >= stop:
                return
        while at < stop:
            n = min(PIECE, stop - at)
            yield silence[:n]
            at += n


def stretched(blocks: Iterator[np.ndarray], speed: float, rate: int) -> Iterator[np.ndarray]:
    """Faster or slower with the same pitch."""
    if speed == 1:
        yield from blocks
        return
    graph = av.filter.Graph()
    source = graph.add_abuffer(sample_rate=rate, format="flt", layout="stereo", time_base=Fraction(1, rate))
    tempo = graph.add("atempo", f"{speed:.6f}")
    sink = graph.add("abuffersink")
    source.link_to(tempo)
    tempo.link_to(sink)
    graph.configure()

    def ready() -> Iterator[np.ndarray]:
        while True:
            try:
                frame = graph.pull()
            except (av.BlockingIOError, av.EOFError):
                return
            yield frame.to_ndarray().reshape(-1, 2).astype(np.float32, copy=False)

    at = 0
    for block in blocks:
        frame = av.AudioFrame.from_ndarray(np.ascontiguousarray(block, np.float32).reshape(1, -1), "flt", "stereo")
        frame.sample_rate, frame.pts, frame.time_base = rate, at, Fraction(1, rate)
        at += len(block)
        graph.push(frame)
        yield from ready()
    graph.push(None)
    yield from ready()


FADE = 0.004  # Seconds at the places where two parts meet that do not belong together. Else there would be a click.


def ramp(samples: np.ndarray, first: int, length: int, rate: int) -> np.ndarray:
    """Fade the ends of a part of ``length`` samples, of which these begin at ``first``."""
    n = min(int(FADE * rate), length // 2)
    if n < 1 or (first >= n and first + len(samples) <= length - n):
        return samples
    place = np.arange(first, first + len(samples), dtype=np.float32) + 0.5
    return samples * np.clip(np.minimum(place, length - place) / n, 0, 1)[:, None].astype(np.float32)


EARLY = 0.0185  # Seconds of source by which ``atempo`` is ahead on average, at every speed. Measured with clicks.
KEEP = 20.0  # Seconds. A shorter loop is kept in memory instead of being decoded for every round.


def programme(reader: SoundReader, first: tuple[float, float], loop: tuple[float, float] | None,
              speed: float, skip: float = 0.0) -> Iterator[np.ndarray]:
    """What is heard when playing ``first``, a range in seconds, and then ``loop`` again and again. Without a gap.

    ``skip`` leaves out that many seconds of it. Where a round begins comes from the sum of the exact lengths, so any
    number of rounds ends where it should."""
    rate, passed, kept = reader.rate, skip, None
    done = round(skip * rate)
    part, once = first, (first[1] - first[0]) / speed
    if skip >= once:
        if loop is None:
            return
        part, skip = loop, (skip - once) % ((loop[1] - loop[0]) / speed)
    if skip:
        part = part[0] + skip * speed, part[1]
    while True:
        passed += (part[1] - part[0]) / speed
        length = round(passed * rate) - done
        done += length
        if kept is not None and part == loop:
            for a in range(0, length, PIECE):
                piece = kept[a : min(a + PIECE, length)]
                yield piece if len(piece) else np.zeros((min(PIECE, length - a), 2), np.float32)
        else:
            keep = [] if part == loop and part[1] - part[0] <= KEEP else None
            at = 0
            early, more = (0.0, 0) if speed == 1 else (EARLY, rate // 10)
            blocks = reader.read(round((part[0] - early) * rate), round(part[1] * rate) + more)
            for block in stretched(blocks, speed, rate):
                block = ramp(block[: length - at], at, length, rate)
                at += len(block)
                if len(block):
                    yield block
                    if keep is not None:
                        keep.append(block)
                if at >= length:
                    break
            if at < length:
                yield np.zeros((length - at, 2), np.float32)
                if keep is not None:
                    keep.append(np.zeros((length - at, 2), np.float32))
            if keep:
                kept = np.concatenate(keep)
        if loop is None:
            return
        part = loop


__all__ = ["SPEEDS", "SoundReader", "limit", "programme", "ramp", "stretched"]
