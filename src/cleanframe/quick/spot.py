"""What the right mouse button offers on the timeline: the place under the mouse and the stretches it lies in.

The playhead stays where it is. Whatever works at the playhead moves it there first, so that the result can be seen.
"""

from __future__ import annotations

from PySide6.QtCore import Property, QObject, Signal, Slot

from ..desk import previews
from ..desk.words import clock

NAMES = {"part": "Export range", "loop": "Loop range", "preview": "This preview", "scene": "This scene",
         "area": "Time of this area"}


class Spot(QObject):
    changed = Signal()

    def __init__(self, studio) -> None:
        super().__init__()
        self.s = studio
        self.frame, self.kind, self.key, self.locked = 0, "", "", False
        self.spans: dict[str, tuple[int, int]] = {}

    @Slot(float, float, result=str)
    def look(self, x: float, y: float) -> str:
        """Take in what is there, and select it if it is an area. Returns its kind."""
        s, line = self.s, self.s.line
        hit = line.hit(x, y)
        self.kind, self.key = hit["kind"], hit.get("id", "")
        self.frame, self.locked = line.frame_at(x), bool(hit.get("locked"))
        self.spans = {}
        if not self.kind:
            return ""
        doc = s.edit.document
        if self.kind == "area":
            s.edit.select(hit["index"])
            self.spans["area"] = doc.layer.start, doc.layer.stop
        preview = previews.under(s.work.previews, self.frame)
        for name, span in (("part", s.part), ("loop", s.loop), ("preview", preview)):
            if span and span[0] <= self.frame < span[1]:
                self.spans[name] = tuple(span)
        if s.cuts.number or s.cuts.done:
            a, b, whole = s.cuts.scene(self.frame)
            if whole and b - a < line.frames():
                self.spans["scene"] = a, b
        self.changed.emit()
        return self.kind

    def _time(self, frame: int) -> str:
        return clock(float(self.s.line.times[min(frame, self.s.line.frames())]))

    @Slot(str)
    def act(self, what: str) -> None:
        """At the place itself."""
        s, line, at = self.s, self.s.line, self.frame
        if s.edit.document is None:
            return
        match what:
            case "go":
                s.play.seek(at)
            case "marker":
                line.addMarker("", at)
            case "loop start" | "loop stop":
                line.loopHere(what[5:], at)
            case "part start" | "part stop":
                line.partHere(what[5:], at)
            case "split" | "start" | "stop":
                s.edit.act(what, at)
            case "preview" | "frame":
                s.play.seek(at)
                s.work.start("clip" if what == "preview" else what)

    @Slot(str, str)
    def span(self, name: str, what: str) -> None:
        """With one of the stretches."""
        s, line = self.s, self.s.line
        span = self.spans.get(name)
        if span is None or s.edit.document is None:
            return
        match what:
            case "preview" | "again":
                s.work.start("span", force=what == "again", span=span)
            case "loop":
                line.set_loop(span)
                s.play.setLoop("custom")
                s.touch()
            case "part":
                line.take_part(span)
            case "export":
                s.dialogs.export(span)
            case "zoom":
                line.show(span)
            case "area":
                s.edit.set_range(*span)
            case "clear":
                s.play.seek(span[0])
                s.commands.run("clear.here")

    def _about(self) -> dict:
        doc = self.s.edit.document
        layer = doc.layer if doc else None
        inside = bool(self.kind == "area" and layer and layer.start < self.frame < layer.stop)
        return {"kind": self.kind, "id": self.key, "title": f"{self._time(self.frame)}   ·   frame {self.frame + 1:,}",
                "split": inside and not self.locked, "locked": self.locked, "name": layer.name if layer else "",
                "part": self.s.part is not None, "loop": self.s.loop is not None}

    def _sections(self) -> list[dict]:
        """From the most to the least particular. An area has its time in its own menu already."""
        return [{"id": n, "title": NAMES[n], "note": f"{self._time(a)} – {self._time(b)}", "preview": n == "preview"}
                for n, (a, b) in self.spans.items() if n != "area"]

    about = Property("QVariantMap", _about, notify=changed)
    sections = Property("QVariantList", _sections, notify=changed)
