"""The areas, their paint and their settings."""

from __future__ import annotations

from dataclasses import asdict, replace

import numpy as np
from PySide6.QtCore import Property, QAbstractListModel, QByteArray, QModelIndex, QObject, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QColor

from ..backends.registry import BACKENDS, PRESETS
from ..desk import changes
from ..desk.marks import Marks
from ..desk.words import area_state, clock, protected_paint, scope
from ..masks import AreaSettings, MaskDocument, RefineSettings, reach_text
from .playback import full_clock

AREA_COLORS = ("#6EA8FE", "#F4A259", "#63C5A4", "#C792EA", "#E5C454", "#F28BA8", "#5CC8E0", "#A3C86D")


class Areas(QAbstractListModel):
    """One row for each area. Rows only change where something is different, so nothing on screen is made anew."""

    ROLES = ("key", "name", "start", "stop", "on", "seen", "locked", "chosen", "painted", "own", "state", "about",
             "percent", "tint", "shield")

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[dict] = []

    def rowCount(self, _parent=QModelIndex()) -> int:  # noqa: B008, N802
        return len(self.rows)

    def roleNames(self) -> dict:  # noqa: N802
        return {Qt.ItemDataRole.UserRole + 1 + n: QByteArray(r.encode()) for n, r in enumerate(self.ROLES)}

    def data(self, index, role):
        n = role - Qt.ItemDataRole.UserRole - 1
        if index.isValid() and index.row() < len(self.rows) and 0 <= n < len(self.ROLES):
            return self.rows[index.row()][self.ROLES[n]]
        return None

    def show(self, rows: list[dict]) -> None:
        old, new = [r["key"] for r in self.rows], [r["key"] for r in rows]
        if old == new:
            for n, row in enumerate(rows):
                if row != self.rows[n]:
                    self.rows[n] = row
                    self.dataChanged.emit(self.index(n), self.index(n))
        elif len(new) == len(old) + 1 and [k for k in new if k in old] == old:
            n = next(k for k, key in enumerate(new) if key not in old)
            self.beginInsertRows(QModelIndex(), n, n)
            self.rows.insert(n, rows[n])
            self.endInsertRows()
            self.show(rows)
        elif len(old) == len(new) + 1 and [k for k in old if k in new] == new:
            n = next(k for k, key in enumerate(old) if key not in new)
            self.beginRemoveRows(QModelIndex(), n, n)
            del self.rows[n]
            self.endRemoveRows()
            self.show(rows)
        else:
            self.beginResetModel()
            self.rows = rows
            self.endResetModel()


class Editor(QObject):
    changed = Signal()  # The areas, their settings or which one is selected.
    remarked = Signal(object)  # The picture of the masks changed: here (x, y, w, h), or everywhere (None).
    countsChanged = Signal()  # noqa: N815
    maskChanged = Signal()  # noqa: N815 -- Whether and how masks are shown.

    def __init__(self, studio) -> None:
        super().__init__()
        self.s = studio
        self.document: MaskDocument | None = None
        self.areas = Areas()
        self.marks = Marks()
        self.counts = self.marks_counts = dict.fromkeys(("paint", "expansion", "feather", "protected", "kept"), 0)
        self._visible = "auto"  # Masks: "auto" hides them where the finished result is on screen, "on", "off".
        self._hidden: frozenset = frozenset()  # Areas whose paint is not on screen, see ``_not_drawn``.
        self._copied: AreaSettings | None = None
        self._count = QTimer(self, singleShot=True, interval=120, timeout=self._count_now)
        self.stroking = False

    # -- opening
    def open(self, document: MaskDocument | None) -> None:
        self.document, self.marks, self._hidden = document, Marks(), frozenset()
        self._visible = "auto"
        if document:
            self.marks.update(document)
            self.remarked.emit(None)
            self._count_now()
        self.refresh()

    # -- telling the window
    def refresh(self) -> None:
        self.areas.show(self._rows())
        self.changed.emit()

    def _rows(self) -> list[dict]:
        out, doc = [], self.document
        for n, x in enumerate(doc.layers if doc else []):
            state = self.s.work.found.areas.get(x.id)
            kind, about = area_state(x, state, self.s.index, *self.s.work.at_work())
            done = state.done / max(1, state.needed) if state else 0.0
            out.append({"key": x.id, "name": x.name, "start": x.start, "stop": x.stop, "on": x.enabled,
                        "seen": x.visible, "locked": x.locked, "chosen": n == doc.current, "painted": not x.is_empty(),
                        "own": x.settings is not None, "state": kind, "about": about, "percent": int(100 * done),
                        "tint": self.tint(n), "shield": x.shielded()})
        return out

    @staticmethod
    def tint(n: int) -> str:
        return AREA_COLORS[n % len(AREA_COLORS)]

    def edited(self, *, paint: bool = True, dirty: bool = True) -> None:
        """Something about the areas changed. Paint that was drawn stroke by stroke is already on screen."""
        if paint:
            self.remark()
        self.refresh()
        self.s.work.document_changed(dirty)

    def remark(self, area: tuple | None = None) -> None:
        if self.document:
            if area is None:
                self._hidden = self._not_drawn()
            box = self.marks.update(self.document, area, self._hidden)
            self.remarked.emit(box)
            self._count.start()

    def _count_now(self) -> None:
        if self.document and not self.stroking:
            self.counts = self.marks.counts(self.document)
            self.countsChanged.emit()

    # -- which masks are on screen
    def colors(self) -> list[tuple[float, float, float, float]]:
        p, out = self.s.prefs, []
        for name in ("paint", "expand", "feather", "protect", "other"):
            c = QColor(p.get(f"color_{name}"))
            strength = p.get("shield_opacity") if name == "protect" else p.get("mask_opacity")
            out.append((c.redF(), c.greenF(), c.blueF(), strength * (0.7 if name == "other" else 1.0)))
        return out

    def marks_shown(self) -> bool:
        return (self.document is not None and self._visible != "off" and not self.s.view.held
                and not (self.s.play.playing and self._visible != "on")
                and (self.s.view.mode != "difference" or self._visible == "on"))

    def _not_drawn(self) -> frozenset:
        """Areas whose paint would mislead: those that are repaired in the picture on screen, and those that are not
        active at this frame. The selected one stays in the second case, so that it can be painted anywhere."""
        shown, view, doc = self.s.shown, self.s.view, self.document
        if not shown:
            return frozenset()
        out = {x.id for x in doc.layers if x is not doc.layer and not x.start <= shown.index < x.stop}
        if self._visible == "auto" and view._mode != "original" and not self.stroking and view._masks == "all":
            out |= set(shown.done)
        return frozenset(out)

    def follow(self) -> None:
        """Draw the masks again if other ones belong on the picture now."""
        if self.document and (not self.s.play.playing or self._visible == "on") \
                and self._not_drawn() != self._hidden:
            self.remark()
            self.maskChanged.emit()

    def hides(self) -> bool:
        """The selected area's paint is hidden, because its result is on screen."""
        return bool(self.document and self.document.layer.id in self._hidden)

    def _set_visible(self, how: str) -> None:
        if how != self._visible:
            self._visible = how
            self.follow()
            self.maskChanged.emit()
            self.s.view.changed.emit()

    @Slot()
    def toggleMasks(self) -> None:  # noqa: N802
        self._set_visible("on" if self._visible == "off" or self.hides() else "off")

    # -- areas
    def locked(self) -> bool:
        """Say so, if the selected area is locked."""
        layer = self.document.layer
        if layer.locked:
            self.s.say(f"“{layer.name}” is locked. Unlock it to change it.", action="lock", button="Unlock")
        return layer.locked

    @Slot(int)
    def select(self, n: int) -> None:
        if self.document and 0 <= n < len(self.document.layers) and n != self.document.current:
            self.document.current = n
            self.remark()
            self.refresh()
            self.s.line.canvas_changed.emit()

    @Slot(str)
    def act(self, what: str, at: int | None = None) -> None:
        """``add``, ``duplicate``, ``delete``, ``clear``, ``clear shield``, ``split``, ``start``, ``stop`` or
        ``whole``. ``at``: the frame it is about, if not the playhead's."""
        doc, here = self.document, self.s.play.position if at is None else at
        if doc is None or (what not in ("add", "duplicate") and self.locked()):
            return
        layer = doc.layer
        match what:
            case "add":
                doc.add_layer()
            case "duplicate":
                doc.duplicate_layer()
            case "delete":
                name = layer.name
                doc.remove_layer(doc.current)
                self.s.say(f"“{name}” was deleted. Its results are kept.", action="undo", button="Undo")
            case "clear":
                if layer.is_empty():
                    return
                doc.clear()
            case "clear shield":
                if layer.protected() is None:
                    return
                doc.clear_protection()
            case "split":
                later = doc.split_layer(here)
                if later is None:
                    return self.s.say("An area can only be split inside its own time.")
                self.s.say(f"Split at frame {here + 1}. Finished results of both parts are kept.", action="undo",
                           button="Undo")
            case "start":
                self.set_range(here, layer.stop if layer.stop > here else doc.n_frames)
                return
            case "stop":
                self.set_range(layer.start if layer.start <= here else 0, here + 1)
                return
            case "whole":
                self.set_range(0, doc.n_frames)
                return
        self.edited()

    def set_range(self, start: int, stop: int, record: bool = True) -> None:
        layer = self.document.layer
        if self.locked() or (start, stop) == (layer.start, layer.stop):
            return
        if record:
            self.document.checkpoint()
        self.document.set_range(start, stop)
        self.edited(paint=False)

    @Slot(int, int)
    def setRange(self, start: int, stop: int) -> None:  # noqa: N802
        self.set_range(start, max(start + 1, stop))

    @Slot(str, str)
    def setTime(self, which: str, text: str) -> None:  # noqa: N802
        """``start`` or ``stop`` as typed: a time, or a frame such as f120. The frame named by ``stop`` is included."""
        layer, frame = self.document.layer, self.s.play.read(text)
        if frame is None:
            return self.s.say("Type a time such as 1:23.5, or a frame such as f120.")
        if which == "start":
            self.set_range(min(frame, layer.stop - 1), layer.stop)
        else:
            stop = frame + (1 if text.strip().lower().startswith("f") else 0)
            self.set_range(layer.start, max(layer.start + 1, min(stop, self.document.n_frames)))

    @Slot(int, str)
    def flip(self, n: int, what: str) -> None:
        """Switch ``on``, ``seen`` or ``locked`` of one area."""
        doc = self.document
        if doc is None or not 0 <= n < len(doc.layers):
            return
        layer = doc.layers[n]
        if what == "on":
            doc.checkpoint()
            layer.enabled = not layer.enabled
        elif what == "seen":
            layer.visible = not layer.visible
        elif what == "locked":
            changes.lock(doc, n, not layer.locked)
            if layer.locked:
                self.s.say(f"“{layer.name}” is locked: its paint, times, settings and results stay as they are.")
        self.edited()

    @Slot(int, str)
    def rename(self, n: int, name: str) -> None:
        name = " ".join(name.split())[:80]
        if self.document and name and name != self.document.layers[n].name:
            self.document.layers[n].name = name
            self.edited(paint=False)

    @Slot(int, int)
    def reorder(self, n: int, to: int) -> None:
        if self.document and 0 <= to < len(self.document.layers) and n != to:
            self.document.checkpoint()
            self.document.move_layer(n, to)
            self.edited()

    @Slot(bool)
    def undo(self, redo: bool = False) -> None:
        doc = self.document
        if doc is None:
            return
        if blocked := doc.blocked_by(redo):
            self.s.say(f"That would change “{blocked.name}”, which is locked. Unlock it first.")
        elif doc.redo() if redo else doc.undo():
            self.edited()
            self.s.line.markersChanged.emit()

    # -- settings of the selected area
    def settings(self) -> AreaSettings:
        return self.document.settings_of(self.document.layer) if self.document else AreaSettings()

    def _apply(self, now: AreaSettings) -> None:
        if self.document is None or now == self.settings() or self.locked():
            return
        kept = changes.change_settings(self.document, now, self.s.work.has_results)
        if self.document.layer.settings is None:
            self.s.store.setValue("backend", now.backend)
        self.edited()
        if kept:
            self.s.say(changes.kept_text(kept))

    @Slot(str, "QVariant")
    def setValue(self, name: str, value) -> None:  # noqa: N802
        now = self.settings()
        limits = {"expand": (-20, 60), "feather": (0, 40), "context": (0.25, 3.0), "window": (0, 400)}
        if name in limits:
            low, high = limits[name]
            value = min(high, max(low, float(value)))
            value = round(value, 2) if name == "context" else round(value)
            if name == "window" and 0 < value < 16:
                value = 16
        self._apply(replace(now, **{name: value}))

    @Slot(str)
    def reset(self, name: str) -> None:
        """One setting, or all four about the mask with ``mask``."""
        usual = changes.usual(self.document.height)
        self._apply(replace(self.settings(), **(usual if name == "mask" else {name: usual[name]})))

    @Slot(str)
    def preset(self, name: str) -> None:
        """``standard``, ``precision``, or the name of one the user made."""
        if self.document is None:
            return
        own = {p["name"]: p for p in self.s.prefs.get("presets")}
        values = changes.PRECISION if name == "precision" else changes.usual(self.document.height) \
            if name == "standard" else {k: v for k, v in own.get(name, {}).items() if k != "name"}
        if values:
            self._apply(replace(self.settings(), **values))

    @Slot(str)
    def savePreset(self, name: str) -> None:  # noqa: N802
        name = " ".join(name.split())[:40]
        if name and name.lower() not in ("standard", "precision"):
            now = {k: v for k, v in asdict(self.settings()).items() if k in changes.PRECISION}
            others = [p for p in self.s.prefs.get("presets") if p["name"] != name]
            self.s.prefs.set("presets", [*others, {"name": name, **now}])
            self.changed.emit()

    @Slot(str)
    def forgetPreset(self, name: str) -> None:  # noqa: N802
        self.s.prefs.set("presets", [p for p in self.s.prefs.get("presets") if p["name"] != name])
        self.changed.emit()

    def preset_name(self) -> str:
        if self.document is None:
            return ""
        now = {k: v for k, v in asdict(self.settings()).items() if k in changes.PRECISION}
        if now == changes.PRECISION:
            return "precision"
        if now == changes.usual(self.document.height):
            return "standard"
        return next((p["name"] for p in self.s.prefs.get("presets")
                     if {k: v for k, v in p.items() if k != "name"} == now), "")

    @Slot(bool)
    def setOwn(self, on: bool) -> None:  # noqa: N802
        if self.document and not self.locked() and on != (self.document.layer.settings is not None):
            self.document.checkpoint()
            self.document.layer.settings = self.document.defaults if on else None
            self.edited()

    @Slot()
    def share(self) -> None:
        if self.document:
            changes.share_settings(self.document)
            self.edited()

    @Slot()
    def copySettings(self) -> None:  # noqa: N802
        self._copied = self.settings()
        self.s.say(f"Copied the settings of “{self.document.layer.name}”.")
        self.changed.emit()

    @Slot()
    def pasteSettings(self) -> None:  # noqa: N802
        """Only for this area, whatever the others use."""
        if self._copied and self.document and not self.locked():
            self.document.checkpoint()
            self.document.layer.settings = self._copied
            self.edited()

    def can_paste(self) -> bool:
        return self._copied is not None

    # -- for QML
    def _selected(self) -> dict:
        doc = self.document
        if doc is None:
            return {"index": -1, "name": "", "start": 0, "stop": 0, "on": True, "seen": True, "locked": False,
                    "own": False, "painted": False, "shield": False, "kept": 0, "about": "", "state": "empty",
                    "startText": "", "stopText": "", "span": ""}
        row = self.areas.rows[doc.current] if doc.current < len(self.areas.rows) else {}
        t, layer = self.s.index.time, doc.layer
        whole = layer.start == 0 and layer.stop == doc.n_frames
        return {**row, "index": doc.current, "kept": protected_paint(layer), "startText": full_clock(t(layer.start)),
                "stopText": full_clock(t(layer.stop)),
                "span": "whole video" if whole else f"{clock(t(layer.start))} – {clock(t(layer.stop))}"}

    def _settings(self) -> dict:
        now = self.settings()
        return {**asdict(now), "own": bool(self.document and self.document.layer.settings is not None),
                "ready": self.s.ready(now.backend), "reach": reach_text(RefineSettings(now.expand, now.feather)),
                "scope": scope(self.document) if self.document else "", "preset": self.preset_name(),
                "usual": changes.usual(self.document.height) if self.document else changes.PRECISION,
                "temporal": BACKENDS[now.backend].temporal}

    def _methods(self) -> list[dict]:
        return [{"id": p.backend, "name": p.label, "about": p.summary, "ready": self.s.ready(p.backend),
                 "model": BACKENDS[p.backend].name} for p in reversed(PRESETS)]

    model = Property(QObject, lambda s: s.areas, constant=True)
    selected = Property("QVariantMap", _selected, notify=changed)
    values = Property("QVariantMap", _settings, notify=changed)
    methods = Property("QVariantList", _methods, notify=changed)
    number = Property(int, lambda s: len(s.document.layers) if s.document else 0, notify=changed)
    pixels = Property("QVariantMap", lambda s: s.counts, notify=countsChanged)
    canPaste = Property(bool, can_paste, notify=changed)  # noqa: N815
    masksOn = Property(str, lambda s: s._visible, _set_visible, notify=maskChanged)  # noqa: N815
    masksHidden = Property(bool, lambda s: s._visible == "off" or s.hides(), notify=maskChanged)  # noqa: N815


def picture_to_bitmap(data: np.ndarray) -> np.ndarray | None:
    import cv2

    try:
        return cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)
    except cv2.error:
        return None
