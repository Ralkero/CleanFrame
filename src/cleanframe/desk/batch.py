"""The same areas for several videos. No Qt.

Only what the user painted and chose goes from one video to the next: masks, times and settings. Every video becomes a
project of its own, with its own identity and its own finished results.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path

from ..masks import MaskDocument, StaticMask
from ..media import FrameIndex, MediaInfo
from ..media.writer import QUALITY_LABELS, default_suffix, encoder
from ..pipeline.export import estimate_size
from ..project import ExportSettings, Project
from . import targets
from .borrow import _fit, moved, scaled
from .words import clock

NO, WARN, INFO = "no", "warn", "info"
SAME_TIME, ALL_TIME = "same", "all"


@dataclass
class Pattern:
    """Where the areas come from: the project that is open."""

    project: Project
    info: MediaInfo
    index: FrameIndex

    @property
    def layers(self) -> list[StaticMask]:
        return self.project.document.used_layers()

    def timed(self) -> list[StaticMask]:
        whole = (0, len(self.index))
        return [x for x in self.layers if (x.start, x.stop) != whole]


@dataclass
class Entry:
    path: Path
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    info: MediaInfo | None = None
    index: FrameIndex | None = None
    error: str = ""  # It cannot be read.
    on: bool = True
    seen: bool = False  # The user has looked at where the areas are.
    shift: tuple[int, int] = (0, 0)  # In stored pixels.
    project_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    notes: list[tuple[str, str]] = field(default_factory=list)

    @property
    def usable(self) -> bool:
        return self.info is not None and not any(level == NO for level, _ in self.notes)


def _shape(info: MediaInfo) -> float:
    return info.width * info.sar[0] / info.sar[1] / info.height


def span_in(layer: StaticMask, pattern: Pattern, index: FrameIndex, times: str) -> tuple[int, int]:
    """When an area is active in another video. Equal bounds mean never. The same time counts, not the same number of
    a frame, because frame rates may differ."""
    if times == ALL_TIME or (layer.start, layer.stop) == (0, len(pattern.index)):
        return 0, len(index)

    def edge(frame: int) -> int:
        if frame >= len(pattern.index):
            return len(index)  # Until the end stays until the end.
        seconds = pattern.index.time(frame)
        if seconds >= index.duration:
            return len(index)
        i = index.at_time(seconds)
        return i + (seconds - index.time(i) > index.time(i + 1) - seconds)

    return edge(layer.start), edge(layer.stop)


def check(pattern: Pattern, entry: Entry, times: str, others: Iterable[Entry] = ()) -> list[tuple[str, str]]:
    """What to know before the areas are used for this video, the worst first."""
    info, index, own = entry.info, entry.index, pattern.info
    notes: list[tuple[str, str]] = []
    if info.fingerprint == own.fingerprint:
        notes.append((NO, "This is the video that is open. Export it as usual."))
    elif any(o is not entry and o.info and o.info.fingerprint == info.fingerprint for o in others):
        notes.append((NO, "The same video is in the list already."))
    size, was = info.display_size, own.display_size
    if info.rotation != own.rotation or abs(_shape(info) / _shape(own) - 1) > 0.01:
        notes.append((NO, f"Its picture has another shape: {size[0]} × {size[1]} instead of {was[0]} × {was[1]}. The "
                          "areas would be in the wrong place. Open it and paint there."))
    elif (info.width, info.height) != (own.width, own.height):
        by = info.height / own.height
        notes.append((WARN if by > 1.5 else INFO, f"The areas are scaled from {was[0]} × {was[1]} to {size[0]} × "
                      f"{size[1]}." + (" The paint is coarse at this size, so look at its edges." if by > 1.5 else "")))
    if times == SAME_TIME and (timed := pattern.timed()):
        spans = [(x, span_in(x, pattern, index, times)) for x in timed]
        never = [x for x, (a, b) in spans if a >= b]
        cut = [x for x, (a, b) in spans if a < b and x.stop < len(pattern.index) and
               pattern.index.time(x.stop) > index.duration + 0.05]
        for x in never:
            notes.append((WARN, f"“{x.name}” begins at {clock(pattern.index.time(x.start))}, after this video has "
                                "ended, so it is left out."))
        for x in cut:
            notes.append((WARN, f"“{x.name}” ends earlier, because this video is shorter."))
        if len(never) == len(pattern.layers):
            notes.append((NO, "No area is active in this video."))
        elif len(never) < len(timed):
            some = next(x for x, (a, b) in spans if a < b)
            a, b = span_in(some, pattern, index, times)
            n = len(timed) - len(never)
            more = f", like {n - 1} other area{'s' * (n > 2)}" if n > 1 else ""
            notes.append((WARN, f"“{some.name}” is only active from {clock(index.time(a))} to {clock(index.time(b))}"
                                f"{more}. Check that the text is there at the same time."))
        if abs(info.frame_rate - own.frame_rate) > 0.02:
            notes.append((INFO, f"It has {info.frame_rate:.4g} frames per second instead of {own.frame_rate:.4g}. "
                                "Areas begin and end at the same time, not at the same frame."))
    if bool(info.hdr) != bool(own.hdr):
        notes.append((WARN, f"This is {info.hdr or 'SDR'} video, and the open one is {own.hdr or 'SDR'}."))
    notes += [(INFO, text) for text in info.warnings]
    if entry.shift != (0, 0) and not document(pattern, entry, times).used_layers():
        notes.append((NO, "The areas were moved out of the picture."))
    return sorted(notes, key=lambda n: (NO, WARN, INFO).index(n[0]))


def document(pattern: Pattern, entry: Entry, times: str) -> MaskDocument:
    info, index, own = entry.info, entry.index, pattern.project.document
    size, by = (info.width, info.height), info.height / pattern.info.height
    out = MaskDocument(*size, len(index))
    out.defaults = scaled(own.defaults, by)
    layers = []
    for x in pattern.layers:
        start, stop = span_in(x, pattern, index, times)
        if start >= stop:
            continue
        settings = scaled(pattern.project.settings_of(x), by)
        layers.append(StaticMask(
            name=x.name, start=start, stop=stop, id=uuid.uuid5(uuid.UUID(entry.project_id), x.id).hex[:12],
            settings=None if settings == out.defaults else settings,
            bitmap=moved(_fit(x.bitmap, size, True), entry.shift),
            protect=moved(_fit(x.protect, size, False), entry.shift) if x.shielded() else None))
    if layers:
        out.layers = layers
        out.current = 0
    return out


def project(pattern: Pattern, entry: Entry, times: str, settings: ExportSettings | None = None) -> Project:
    doc = document(pattern, entry, times)
    return Project(entry.info.identity(), (entry.info.width, entry.info.height), doc, doc.defaults.refine,
                   replace(pattern.project.process), settings or ExportSettings(), id=entry.project_id)


def target(entry: Entry, folder: Path, names: str, suffix: str, settings: ExportSettings, taken: Iterable) -> Path:
    """Where this video goes: a name that nothing has yet."""
    stem = Path(entry.info.path).stem
    name = targets.fill(names, name=stem, project=stem, range="", height=f"{entry.info.display_size[1]}p",
                        codec=encoder(settings.encoder).family if settings.encoder else entry.info.codec,
                        quality=settings.quality)
    return targets.free(folder / f"{name}{suffix or default_suffix(entry.info)}", taken)


def size_of(entry: Entry, settings: ExportSettings) -> int:
    return estimate_size(entry.info, len(entry.index), settings.quality)


def facts(info: MediaInfo, index: FrameIndex) -> str:
    w, h = info.display_size
    return f"{w} × {h}   ·   {info.frame_rate:.4g} fps   ·   {clock(index.duration)}"


__all__ = ["ALL_TIME", "INFO", "NO", "QUALITY_LABELS", "SAME_TIME", "WARN", "Entry", "Pattern", "check", "document",
           "facts", "project", "size_of", "span_in", "target"]
