"""Frame-accurate streaming decode."""

from __future__ import annotations

from collections.abc import Iterator

import av

from ..errors import MediaError
from .probe import FrameIndex, MediaInfo, open_input


class FrameReader:
    """Decodes frames by index. Keeps one decoder open and only seeks when it has to."""

    def __init__(self, info: MediaInfo, index: FrameIndex, threads: int = 0, tolerant: bool = False) -> None:
        """``threads`` for decoding, 0 for as many as the processor has. Each holds a frame or two of its own.
        ``tolerant``: a piece of the file that cannot be decoded is counted in ``damaged`` and left out, instead of
        ending everything. Only for an export that the user allowed to leave frames out."""
        self.info = info
        self.tolerant, self.damaged = tolerant, 0
        # Pictures that were passed over because they came without a time, or with one that is none of the video's.
        self.untimed = self.strangers = 0
        self.threads = threads
        self.index = index
        self._container = None
        self._iter: Iterator[tuple[int, av.VideoFrame]] | None = None
        self._next = -1  # Index the open iterator will produce next.

    def __enter__(self) -> FrameReader:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._iter = None
        if self._container is not None:
            self._container.close()
            self._container = None

    def _open(self) -> None:
        self.close()
        self._container = open_input(self.info.path)
        stream = self._container.streams[self.info.video_stream]
        stream.thread_type = "AUTO"
        if self.threads:
            stream.codec_context.thread_count = self.threads

    def _start(self, start: int) -> Iterator[tuple[int, av.VideoFrame]]:
        if self._container is None:
            self._open()
        first_pts, target = int(self.index.pts[0]), int(self.index.pts[start])
        # Some containers land after the target when frames are reordered, so step further back until the
        # first decoded frame is at or before it. The last resort is reading from the beginning.
        for back in (0, 2, 10, None):
            stream = self._container.streams[self.info.video_stream]
            if back is None:
                self._open()
                stream = self._container.streams[self.info.video_stream]
            else:
                offset = max(first_pts, target - int(back / float(self.index.time_base)))
                try:
                    self._container.seek(offset, stream=stream, backward=True, any_frame=False)
                except av.FFmpegError:
                    continue
            frames = self._decode(self._container, stream)
            first = next(frames, None)
            if first is not None and (first[0] <= start or back is None):
                return self._skip_to(first, frames, start)
        return iter(())

    def _pictures(self, container: av.container.InputContainer, stream: av.VideoStream) -> Iterator:
        if not self.tolerant:
            yield from container.decode(stream)
            return
        for packet in container.demux(stream):
            try:
                yield from packet.decode()
            except av.error.InvalidDataError:
                self.damaged += 1

    def _decode(self, container: av.container.InputContainer, stream: av.VideoStream) -> Iterator:
        try:
            for frame in self._pictures(container, stream):
                if frame.pts is None:
                    self.untimed += 1
                    continue
                i = self.index.lookup(frame.pts)
                if i is None:
                    self.strangers += 1
                else:
                    yield i, frame
        except av.FFmpegError as exc:
            raise MediaError(
                "Part of the video could not be decoded.",
                f"The file looks damaged. Try selecting a time range that avoids the damaged part.\n\n{exc}",
            ) from exc

    @staticmethod
    def _skip_to(first: tuple, frames: Iterator, start: int) -> Iterator[tuple[int, av.VideoFrame]]:
        if first[0] >= start:
            yield first
        for item in frames:
            if item[0] >= start:
                yield item

    def frames(self, start: int = 0, stop: int | None = None) -> Iterator[tuple[int, av.VideoFrame]]:
        """Yield ``(index, frame)`` for ``start <= index < stop``, in display order."""
        stop = len(self.index) if stop is None else min(stop, len(self.index))
        if start >= stop:
            return
        # A short jump forward is cheaper to decode through than to seek.
        if self._iter is None or not (self._next <= start <= self._next + 24):
            self._iter = self._start(start)
        for i, frame in self._iter:
            self._next = i + 1
            if i < start:
                continue
            if i >= stop:
                self._iter = None  # This frame is consumed, so the next request must seek again.
                return
            yield i, frame
            if i + 1 >= stop:
                return
        self._iter = None

    def frame(self, i: int, exact: bool = False) -> av.VideoFrame:
        """``exact``: this frame or an error. Otherwise the next one may stand in, which is fine for looking at a
        video and wrong for checking one."""
        for j, frame in self.frames(i, i + 1):
            if j == i:
                return frame
        if exact:
            raise MediaError(f"Frame {i + 1} could not be decoded.", "The file may be damaged at this point.")
        # A damaged file can be missing a frame; show the nearest one after it instead of failing.
        for _, frame in self.frames(i, min(i + 30, len(self.index))):
            return frame
        raise MediaError(f"Frame {i} could not be decoded.", "The file may be damaged at this point.")
