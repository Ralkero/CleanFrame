"""Files that were open lately, and how they were looked at. Stays on this computer."""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import Property, QObject, Signal, Slot

from .. import paths
from ..pipeline.store import read_json, write_json

MOST = 20


class Recent(QObject):
    changed = Signal()

    def __init__(self, prefs) -> None:
        super().__init__()
        self.prefs = prefs
        self.file = paths.home() / "recent.json"
        data = read_json(self.file) or {}
        self.items: list[dict] = [i for i in data.get("files", []) if isinstance(i, dict) and i.get("path")]
        prefs.changed.connect(lambda name: self.clear(True) if name == "history" and not prefs.get("history") else None)

    def _write(self) -> None:
        pinned = [i for i in self.items if i.get("pinned")]
        others = sorted((i for i in self.items if not i.get("pinned")), key=lambda i: -i.get("when", 0))[:MOST]
        self.items = sorted([*pinned, *others], key=lambda i: (not i.get("pinned"), -i.get("when", 0)))
        try:
            if self.items:
                write_json(self.file, {"files": self.items})
            else:
                self.file.unlink(missing_ok=True)
        except OSError:
            pass  # Only a convenience.
        self.changed.emit()

    def find(self, path: str) -> dict | None:
        return next((i for i in self.items if Path(i["path"]) == Path(path)), None)

    def note(self, path: str, video: str, view: dict | None = None) -> None:
        """This file is open, or was until now and looked like ``view``."""
        if not self.prefs.get("history"):
            return
        item = self.find(path)
        if item is None:
            item = {"path": str(path)}
            self.items.append(item)
        item |= {"video": video, "when": time.time()} | ({"view": view} if view else {})
        self._write()

    def view_of(self, path: str) -> dict:
        return (self.find(path) or {}).get("view") or {}

    @Slot(str)
    def pin(self, path: str) -> None:
        if item := self.find(path):
            item["pinned"] = not item.get("pinned")
            self._write()

    @Slot(str)
    def forget(self, path: str) -> None:
        self.items = [i for i in self.items if Path(i["path"]) != Path(path)]
        self._write()

    @Slot(bool)
    def clear(self, pinned: bool = False) -> None:
        self.items = [] if pinned else [i for i in self.items if i.get("pinned")]
        self._write()

    @staticmethod
    def folder(path: Path) -> str:
        return str(path.parent)

    def _list(self) -> list[dict]:
        out = []
        for i in self.items:
            p = Path(i["path"])
            project = p.suffix.lower() == ".cleanframe"
            out.append({"path": i["path"], "name": p.stem if project else p.name, "folder": self.folder(p),
                        "project": project, "pinned": bool(i.get("pinned")), "there": p.is_file(),
                        "when": time.strftime("%d %b, %H:%M", time.localtime(i.get("when", 0)))})
        return out

    files = Property("QVariantList", _list, notify=changed)
