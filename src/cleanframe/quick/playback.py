"""The playhead: moving it, playing and repeating."""

from __future__ import annotations

from PySide6.QtCore import Property, QObject, Signal, Slot

from ..desk import previews
from ..desk.words import clock, read_time

SPEEDS = (0.1, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 4.0)
LOOPS = {"off": "No repeat", "preview": "Repeat the preview", "area": "Repeat the selected area",
         "custom": "Repeat the loop range", "part": "Repeat the export range", "video": "Repeat the whole video"}


class Playback(QObject):
    moved = Signal()
    stateChanged = Signal()  # noqa: N815

    def __init__(self, studio) -> None:
        super().__init__()
        self.s = studio
        self.position, self.playing, self.speed = 0, False, 1.0
        self.after = 0  # Play as soon as this question about results is answered.

    @property
    def index(self):
        return self.s.index

    def open(self) -> None:
        self.position, self.playing, self.after = 0, False, 0
        self.moved.emit()
        self.stateChanged.emit()

    # -- moving
    @Slot(int)
    def seek(self, i: int) -> None:
        if self.index is None:
            return
        self.s.work.stop_following()
        ran = self._end()
        i = min(max(0, i), len(self.index) - 1)
        if ran or i != self.position or self.s.shown is None or self.s.shown.index != i:
            moved, self.position = i != self.position, i
            self.s.player.show_frame(i)
            if moved:
                self.s.hearing.moved()
        self.moved.emit()

    @Slot(int)
    def step(self, frames: int) -> None:
        self.seek(self.position + frames)

    @Slot(float)
    def skip(self, seconds: float) -> None:
        """By time, not by a number of frames, so that uneven videos move by the same."""
        if self.index is not None:
            self.seek(self.index.at_time(max(0.0, self.index.time(self.position) + seconds)))

    def read(self, text: str) -> int | None:
        """The frame that is meant by a time, or by a number after an f. The end of the video counts as one, too."""
        text = text.strip().lower()
        if text.startswith("f") and text[1:].strip().isdigit():
            return min(max(0, int(text[1:]) - 1), len(self.index) - 1)
        seconds = read_time(text)
        if seconds is None:
            return None
        # Shown times are rounded to a millisecond, so what was copied from here has to find its frame again.
        return len(self.index) if seconds >= self.index.duration - 0.0005 else self.index.at_time(seconds + 0.0005)

    @Slot(str)
    def jump(self, where: str) -> None:
        """``first``, ``last``, or the next (``+``) or previous (``-``) ``marker``, ``preview``, ``unfinished`` part,
        ``scene`` or ``edge`` of an area, as in ``+marker``."""
        if self.index is None:
            return
        if where in ("first", "last"):
            return self.seek(0 if where == "first" else len(self.index) - 1)
        way, what = 1 if where[0] == "+" else -1, where[1:]
        if what == "marker":
            places = [(m.frame, 0) for m in self.s.edit.document.markers]
        elif what == "preview":
            places = self.s.work.previews
        elif what == "scene":
            return self._to_scene(way)
        elif what == "edge":
            places = [(p, 0) for x in self.s.edit.document.layers for p in (x.start, x.stop - 1)]
        else:
            places = [(a, b) for a, b, level in self.s.work.found.coverage if level < 3]
        there = previews.neighbour(list(places), self.position, way)
        if there is None:
            name = {"marker": "marker", "preview": "preview", "edge": "start or end of an area"}.get(
                what, "unfinished part")
            return self.s.say(f"There is no {'later' if way > 0 else 'earlier'} {name}.")
        self.seek(there)

    def _to_scene(self, way: int) -> None:
        cuts, at = self.s.cuts, self.position
        there = previews.neighbour([(c, 0) for c in (0, *cuts.cuts)], at, way)
        end = there if there is not None else len(self.index) if way > 0 else 0
        open_ = not cuts.known[min(at, end) : max(at, end)].all()
        if there is not None:
            self.seek(there)
        if cuts._search and open_:
            self.s.say(f"The search for scene cuts is at {cuts.share:.0%}, so there may be more.")
        elif open_:
            self.s.say("This part of the video was not searched for scene cuts yet.", action="scenes.find",
                       button="Find them")
        elif there is None:
            self.s.say(f"There is no {'later' if way > 0 else 'earlier'} scene.")

    # -- playing
    def loop_range(self, at: int | None = None) -> tuple[int, int] | None:
        """What would repeat when playing from here."""
        at, n = self.position if at is None else at, len(self.index)
        match self.s.prefs.get("loop"):
            case "preview":
                return previews.under(self.s.work.previews, at)
            case "area":
                return self.s.edit.document.layer.start, self.s.edit.document.layer.stop
            case "custom":
                return self.s.loop
            case "part":
                return self.s.part or (0, n)
            case "video":
                return 0, n
        return None

    @Slot()
    def toggle(self) -> None:
        if self.playing:
            self.seek(self.position)
        elif self.index is not None:
            self.play()

    def play(self, start: int | None = None) -> None:
        self.s.work.stop_following()
        n = len(self.index)
        start = self.position if start is None else start
        again = self.loop_range(start)
        if again:
            if not again[0] <= start < again[1] - (1 if again[1] - again[0] > 1 else 0):
                start = again[0]
            stop = again[1]
        else:
            start, stop = 0 if start >= n - 1 else start, n
        self.after = 0
        self.playing, self.position = True, start
        self.s.player.play(start, stop, self.speed, again or False)
        self.stateChanged.emit()
        self.moved.emit()

    def halt(self) -> None:
        """Stay at the frame that is shown."""
        if self._end():
            self.s.player.show_frame(self.position)  # The player goes on until it is asked for something else.

    def _end(self) -> bool:
        """Whether it was playing. Whoever calls this has to give the player something else to do."""
        self.after, ran = 0, self.playing
        if ran:
            self.playing = False
            self.stateChanged.emit()
        return ran

    def restart(self) -> None:
        """Take over a new speed or range while playing."""
        if self.playing:
            self.play(self.position)

    def ended(self) -> None:
        """The player reached the end by itself and shows the last frame."""
        if self.playing:
            self.playing = False
            self.position = len(self.index) - 1
            self.stateChanged.emit()
            self.moved.emit()

    def follow(self, i: int) -> None:
        """The player shows this frame now."""
        if self.playing and i != self.position:
            self.position = i
            self.moved.emit()

    @Slot(float)
    def setSpeed(self, speed: float) -> None:  # noqa: N802
        speed = min(8.0, max(0.05, speed))
        if speed != self.speed:
            self.speed = speed
            self.restart()
            self.stateChanged.emit()

    @Slot(int)
    def faster(self, by: int) -> None:
        near = min(range(len(SPEEDS)), key=lambda n: abs(SPEEDS[n] - self.speed))
        self.setSpeed(SPEEDS[min(len(SPEEDS) - 1, max(0, near + by))])

    @Slot(str)
    def setLoop(self, how: str) -> None:  # noqa: N802
        if how == "custom" and not self.s.loop and self.index is not None:
            self.s.line.loop_around()
        self.s.prefs.set("loop", how)
        self.restart()
        self.stateChanged.emit()

    # -- for QML
    def _time(self) -> float:
        return self.index.time(self.position) if self.index is not None else 0.0

    frame = Property(int, lambda s: s.position, notify=moved)
    frames = Property(int, lambda s: len(s.index) if s.index is not None else 0, notify=stateChanged)
    seconds = Property(float, _time, notify=moved)
    timeText = Property(str, lambda s: full_clock(s._time()), notify=moved)  # noqa: N815
    lengthText = Property(str, lambda s: full_clock(s.index.duration if s.index is not None else 0.0),  # noqa: N815
                          notify=stateChanged)
    isPlaying = Property(bool, lambda s: s.playing, notify=stateChanged)  # noqa: N815
    rate = Property(float, lambda s: s.speed, notify=stateChanged)
    rates = Property("QVariantList", lambda _s: list(SPEEDS), constant=True)
    loops = Property("QVariantList", lambda _s: [{"id": k, "name": v} for k, v in LOOPS.items()], constant=True)


def full_clock(seconds: float) -> str:
    """Always with hours if there are any, and milliseconds, so that its width stays the same."""
    ms = round(max(0.0, seconds) * 1000)
    h, m, s = ms // 3600000, ms // 60000 % 60, ms // 1000 % 60
    return (f"{h}:{m:02d}" if h else f"{m:02d}") + f":{s:02d}.{ms % 1000:03d}"


__all__ = ["LOOPS", "SPEEDS", "Playback", "clock", "full_clock", "read_time"]
