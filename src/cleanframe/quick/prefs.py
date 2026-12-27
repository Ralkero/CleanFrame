"""What the user likes, kept between sessions. None of it is part of a project or changes a result."""

from __future__ import annotations

import json
import logging

from PySide6.QtCore import QObject, QSettings, Signal
from PySide6.QtQml import QJSValue, QQmlPropertyMap

from .theme import C

log = logging.getLogger(__name__)
SECTIONS = {"areas": True, "time": True, "mask": True, "method": True, "advanced": False, "info": False}
DEFAULTS = {
    # Previews and playback
    "autoplay": True, "loop": "preview", "clip": 3.0,
    # Sound. ``output`` is empty for the one the system uses, ``sound_delay`` is in milliseconds.
    "volume": 0.8, "muted": False, "output": "", "sound_delay": 0.0, "scrub_sound": False,
    "wave": True, "wave_height": 36.0, "wave_stereo": False,
    # Timeline
    "hover": True, "snap": True, "follow": True, "centered": False,
    "overview": True, "scenes": True, "follow_render": False,
    # Masks
    "color_paint": C["paint"], "color_expand": C["expand"], "color_feather": C["feather"],
    "color_protect": C["protect"], "color_other": C["other"], "mask_opacity": 0.5, "shield_opacity": 0.5,
    "legend": True, "presets": [],
    # Magnifier
    "lens_zoom": 4.0, "lens_docked": False, "lens_grid": True,
    # Exports. ``export_last`` are the choices of the last one.
    "export_name": "{name} - cleaned{range}", "export_last": {}, "export_folders": [],
    # Long work. ``notify`` is "off", "job" for each one, or "queue" for when everything is done.
    "notify": "queue", "notify_sound": False, "taskbar": True, "tray": False, "to_tray": False, "stay_awake": True,
    "queue_details": False,
    # Keys of commands that are not the usual ones: a list for each command.
    "keys": {},
    # Files
    "history": True, "reopen": False,
    # Layout
    "workspace": "standard", "density": "auto", "reduced_motion": False, "show_tools": True, "show_inspector": True,
    "show_timeline": True, "timeline_height": 208.0, "inspector_width": 316.0, "sections": SECTIONS,
    "window": [], "maximized": False,
}


class Prefs(QObject):
    """``map`` is what QML reads and writes. Values that make no sense are replaced by the usual ones."""

    changed = Signal(str)

    def __init__(self, store: QSettings) -> None:
        super().__init__()
        self.store = store
        self.map = QQmlPropertyMap(self)
        self._values = {}
        for name, usual in DEFAULTS.items():
            value = usual
            if (text := store.value(f"quick/{name}")) is not None:
                try:
                    value = json.loads(text)
                    if type(value) is not type(usual) and not (isinstance(usual, float) and isinstance(value, int)):
                        value = usual
                except (TypeError, ValueError):
                    log.warning("The setting %s could not be read", name)
            if name == "sections":
                value = {**SECTIONS, **{k: bool(v) for k, v in value.items() if k in SECTIONS}}
            self._values[name] = value
            self.map.insert(name, value)
        self.map.valueChanged.connect(self._from_qml)

    def get(self, name: str):
        return self._values[name]

    def set(self, name: str, value) -> None:
        if value != self._values[name]:
            self._keep(name, value)
            self.map.insert(name, value)
            self.changed.emit(name)

    def reset(self, *names: str) -> None:
        for name in names:
            self.set(name, DEFAULTS[name])

    def _from_qml(self, name: str, value) -> None:
        if isinstance(value, QJSValue):  # Lists and objects made in QML.
            value = value.toVariant()
        if name in DEFAULTS and value != self._values[name]:
            self._keep(name, value)
            self.changed.emit(name)

    def _keep(self, name: str, value) -> None:
        self._values[name] = value
        self.store.setValue(f"quick/{name}", json.dumps(value))
