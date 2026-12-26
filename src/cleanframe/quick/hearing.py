"""Sound, as the window shows and sets it. QML knows this object as ``studio.sound``. None of it changes an export."""

from __future__ import annotations

import time

from PySide6.QtCore import Property, QLocale, QObject, QTimer, Signal, Slot

from ..desk.sound import Plan, Sound

STEP = 0.05
BLIP = 0.09  # Seconds of sound for one frame while moving the playhead, if that is wanted.


class Hearing(QObject):
    changed = Signal()
    outputsChanged = Signal()  # noqa: N815

    def __init__(self, studio) -> None:
        super().__init__()
        self.s = studio
        self.track: int | None = None  # The number of the stream in the file.
        self.box = Sound()
        self.box.changed.connect(self.changed)
        self._outputs: list[tuple[str, str]] = []
        self._later = QTimer(self, singleShot=True, interval=40, timeout=self._blip)
        self.box.choose_output(studio.prefs.get("output"))
        self._loud()
        studio.prefs.changed.connect(self._pref)
        studio.player.sound = self.box
        self._delay()

    def open(self, info, index) -> None:
        tracks = info.audio if info else []
        self.track = tracks[0].index if tracks else None
        if info:
            self.box.open(info, index, self.track)
        else:
            self.box.unload()
        self.s.waves.open(info, index, self.track)
        self.s.line.changed.emit()
        self.changed.emit()

    def close(self) -> None:
        self._later.stop()
        self.s.player.sound = None
        self.box.close()

    # -- settings
    def _pref(self, name: str) -> None:
        if name in ("volume", "muted"):
            self._loud()
            self.changed.emit()
        elif name == "output":
            self.box.choose_output(self.s.prefs.get("output"))
            self.changed.emit()
        elif name == "sound_delay":
            self._delay()
            self.s.play.restart()

    def _loud(self) -> None:
        self.box.set_level(0.0 if self.s.prefs.get("muted") else self.s.prefs.get("volume"))

    def _delay(self) -> None:
        self.s.player.late = self.s.prefs.get("sound_delay") / 1000

    @Slot(float)
    def setVolume(self, level: float) -> None:  # noqa: N802
        level = round(min(1.0, max(0.0, level)), 3)
        self.s.prefs.set("volume", level)
        if level > 0:  # Whoever turns it up wants to hear something.
            self.s.prefs.set("muted", False)

    def louder(self, way: int) -> None:
        self.setVolume(round(self.s.prefs.get("volume") / STEP + way) * STEP)

    @Slot()
    def toggle(self) -> None:
        self.s.prefs.set("muted", not self.s.prefs.get("muted"))
        if not self.s.prefs.get("muted") and self.s.prefs.get("volume") == 0:
            self.s.prefs.set("volume", 0.5)

    @Slot(int)
    def setTrack(self, number: int) -> None:  # noqa: N802
        if number != self.track and self.s.info and any(t.index == number for t in self.s.info.audio):
            self.track = number
            self.box.choose_track(number)
            self.s.waves.open(self.s.info, self.s.index, number)
            self.changed.emit()

    def next_track(self) -> None:
        numbers = [t.index for t in self.s.info.audio]
        self.setTrack(numbers[(numbers.index(self.track) + 1) % len(numbers)])

    @Slot()
    def lookForOutputs(self) -> None:  # noqa: N802
        """When a list of them is about to be shown."""
        self._outputs = self.box.outputs()
        self.outputsChanged.emit()

    # -- while the playhead is moved by hand
    def moved(self) -> None:
        if self.s.prefs.get("scrub_sound") and self.track is not None and not self._later.isActive():
            self._later.start()

    def _blip(self) -> None:
        play = self.s.play
        if self.s.index is None or play.playing:
            return
        at = self.s.index.time(play.position)
        plan = Plan((at, min(at + BLIP, self.s.index.duration)), None, 1.0)
        plan.clock.begin(time.perf_counter() + 0.05)
        self.box.play(plan)

    # -- for QML
    def _about(self) -> dict:
        prefs, state = self.s.prefs, self.box.state
        volume, off = prefs.get("volume"), prefs.get("muted")
        if self.s.info is not None and self.track is None:
            state = "none"
        text = {"none": "This video has no sound",
                "speed": "No sound at this speed. It plays from 0.5× to 2×",
                "device": "There is no sound output, so the video plays silently. Sound comes back with the output",
                "damaged": "This sound track cannot be decoded"}.get(state if self.s.info else "ok", "")
        icon = "volume-off" if text else "volume-x" if off or not volume else \
            "volume" if volume < 0.34 else "volume-1" if volume < 0.67 else "volume-2"
        return {"has": self.track is not None, "state": state, "problem": text, "icon": icon, "volume": volume,
                "muted": off, "percent": f"{round(volume * 100)} %", "detail": self.box.detail}

    def _tracks(self) -> list[dict]:
        return [{"id": t.index, "name": f"{n}. {t.title or language(t.language) or 'Sound track'}",
                 "note": " · ".join(x for x in (language(t.language) if t.title else "", t.codec, t.detail) if x)}
                for n, t in enumerate(self.s.info.audio if self.s.info else [], 1)]

    def _list(self) -> list[dict]:
        chosen = self.s.prefs.get("output")
        out = [{"id": "", "name": "The Windows default" if _windows() else "The system default"},
               *({"id": k, "name": n} for k, n in self._outputs)]
        if chosen and all(o["id"] != chosen for o in out):
            out.append({"id": chosen, "name": "The chosen one, not connected"})
        return out

    now = Property("QVariantMap", _about, notify=changed)
    tracks = Property("QVariantList", _tracks, notify=changed)
    current = Property(int, lambda s: -1 if s.track is None else s.track, notify=changed)
    outputs = Property("QVariantList", _list, notify=outputsChanged)


def language(code: str) -> str:
    """``eng`` is English. Files say ``und`` when nobody said."""
    found = QLocale.codeToLanguage(code) if code else QLocale.Language.AnyLanguage
    return code.replace("und", "") if found in (QLocale.Language.AnyLanguage, QLocale.Language.C) else \
        QLocale.languageToString(found)


def _windows() -> bool:
    import sys

    return sys.platform == "win32"
