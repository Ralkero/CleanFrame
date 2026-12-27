"""Saving an edit: what to remove, how, and how to export. The source video is referenced, never changed.

A project is a zip holding ``project.json`` and one PNG per mask. The same file is how the interface hands work to
the inference process.
"""

from __future__ import annotations

import json
import shutil
import uuid
import zipfile
import zlib
from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2
import numpy as np

from . import __version__
from .errors import CleanFrameError
from .masks import AreaSettings, MaskDocument, RefineSettings, StaticMask

# 1: version 0.1. 2: identity, settings per area, visibility, locks and the list of previews.
# 3: protected pixels, markers and a loop range. A project that has none of them is still written as 2, so that
#    CleanFrame 0.3.0-beta.1 can open it. One that has them is refused there, rather than losing them without a word.
FORMAT = 3


@dataclass
class ProcessSettings:
    backend: str = "propainter"
    device: str = "auto"
    context: float = 1.0
    window: int = 0  # 0 lets CleanFrame decide.
    vram_limit_gb: float = 0.0  # 0 means no limit beyond what is free.
    ram_limit_gb: float = 0.0
    # Frames that cannot be read while reconstructing. See pipeline/integrity.py.
    strict_input: bool = False  # Refuse to let another frame stand in, and do not use results made that way.
    stand_in_limit: int = 5  # Otherwise: how many frames away a stand-in may be.


@dataclass
class ExportSettings:
    encoder: str = ""  # Empty matches the source.
    quality: str = "high"
    keep_subtitles: bool = True


@dataclass(frozen=True)
class Marker:
    """A note about one frame. It changes nothing about the result."""

    frame: int
    name: str = ""
    note: str = ""
    kind: str = ""  # One of ``MARKER_KINDS``, or empty.
    color: str = ""  # Empty takes the kind's.
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])


MARKER_KINDS = {  # Name and colour. All are optional.
    "review": ("Review", "#579DFF"), "artifact": ("Artifact", "#F0646A"), "residue": ("Residual text", "#FF9A3D"),
    "scene": ("Scene transition", "#B78CFF"), "approved": ("Approved", "#42C98A"),
    "fix": ("Needs correction", "#E8B45B")}


@dataclass
class Project:
    source: dict
    size: tuple[int, int]
    document: MaskDocument
    refine: RefineSettings = field(default_factory=RefineSettings)
    process: ProcessSettings = field(default_factory=ProcessSettings)
    export: ExportSettings = field(default_factory=ExportSettings)
    id: str = field(default_factory=lambda: uuid.uuid4().hex)  # Stays the same when the file is moved or renamed.
    previews: list[tuple[int, int]] = field(default_factory=list)
    opened_format: int = FORMAT
    markers: list[Marker] = field(default_factory=list)
    loop: tuple[int, int] | None = None  # What playback repeats, if the user chose a range.
    export_range: tuple[int, int] | None = None  # The frames to export, if not all: [first, after the last).
    extra: dict = field(default_factory=dict)  # Entries this version does not know. They are written back unchanged.

    def format(self) -> int:
        """The oldest format that can hold everything in this project."""
        return 3 if self.markers or self.loop or any(x.protected() is not None for x in self.document.layers) else 2

    def defaults(self) -> AreaSettings:
        p, r = self.process, self.refine
        return AreaSettings(p.backend, r.expand, r.feather, p.context, p.window)

    def settings_of(self, layer: StaticMask) -> AreaSettings:
        return layer.settings or self.defaults()

    def save(self, path: Path) -> None:
        new = self.format()
        if self.opened_format < new and path.exists():
            # The older app cannot open the new format, so leave it a copy it can.
            which = "before update" if self.opened_format < 2 else "for CleanFrame 0.3"
            keep = path.with_name(f"{path.stem} ({which}){path.suffix}")
            if not keep.exists():
                shutil.copy2(path, keep)
        self._write(path)
        self.opened_format = new

    def _write(self, path: Path) -> None:
        doc, new = self.document, self.format()
        data = {
            **self.extra,
            "format": new,
            "id": self.id,
            "app_version": __version__,
            "source": self.source,
            "width": doc.width, "height": doc.height, "frames": doc.n_frames,
            "refine": asdict(self.refine), "process": asdict(self.process), "export": asdict(self.export),
            "current": doc.current, "previews": [list(r) for r in self.previews],
            "layers": [{"id": x.id, "kind": x.kind, "name": x.name, "start": x.start, "stop": x.stop,
                        "enabled": x.enabled, "visible": x.visible, "locked": x.locked,
                        "settings": asdict(x.settings) if x.settings else None,
                        "mask": f"masks/{x.id}.png",
                        **({"protect": f"protect/{x.id}.png"} if x.protected() is not None else {})}
                       for x in doc.layers],
        }
        if new >= 3:
            data["markers"] = [asdict(m) for m in self.markers]
            data["loop"] = list(self.loop) if self.loop else None
        if self.export_range:  # Older versions do not know it, and then export everything.
            data["export_range"] = list(self.export_range)
        partial = path.with_name(path.name + ".part")
        with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("project.json", json.dumps(data, indent=1))
            for x in doc.layers:
                z.writestr(f"masks/{x.id}.png", cv2.imencode(".png", x.bitmap)[1].tobytes())
                if x.protected() is not None:
                    z.writestr(f"protect/{x.id}.png", cv2.imencode(".png", x.protect)[1].tobytes())
        partial.replace(path)

    @classmethod
    def load(cls, path: Path) -> Project:
        try:
            with zipfile.ZipFile(path) as z:
                raw = json.loads(z.read("project.json"))
                opened = raw.get("format", 0)
                data = migrate(raw)

                def picture(name: str) -> np.ndarray:
                    bitmap = cv2.imdecode(np.frombuffer(z.read(name), np.uint8), cv2.IMREAD_GRAYSCALE)
                    if bitmap is None or bitmap.shape != (doc.height, doc.width):
                        raise ValueError("mask does not match the video size")
                    return bitmap

                doc = MaskDocument(data["width"], data["height"], data["frames"])
                doc.layers = []
                for x in data["layers"]:
                    if x["kind"] != "static":
                        raise CleanFrameError(f"This project uses “{x['kind']}” masks, which this version of "
                                              "CleanFrame does not support.", "Update CleanFrame and try again.")
                    doc.layers.append(StaticMask(name=x["name"], start=x["start"], stop=x["stop"],
                                                 enabled=x["enabled"], id=x["id"], bitmap=picture(x["mask"]),
                                                 protect=picture(x["protect"]) if x.get("protect") else None,
                                                 visible=x["visible"], locked=x["locked"],
                                                 settings=_known(AreaSettings, x["settings"]) if x["settings"]
                                                 else None))
                if not doc.layers:
                    doc.add_layer(record=False)
                doc.current = min(max(0, data.get("current", 0)), len(doc.layers) - 1)
                markers = [_known(Marker, m) for m in data.get("markers") or [] if 0 <= m["frame"] < doc.n_frames]
                loop, part = (tuple(int(v) for v in data[k]) if data.get(k) else None for k in ("loop", "export_range"))
                if loop and not 0 <= loop[0] < loop[1] <= doc.n_frames:
                    loop = None
                if part and not 0 <= part[0] < part[1] <= doc.n_frames:
                    part = None
        except (OSError, KeyError, ValueError, TypeError, zipfile.BadZipFile, zlib.error) as exc:
            raise CleanFrameError(f"“{Path(path).name}” is not a readable CleanFrame project.",
                                  f"Details: {exc}") from exc
        project = cls(data["source"], (doc.width, doc.height), doc, _known(RefineSettings, data["refine"]),
                      _known(ProcessSettings, data["process"]), _known(ExportSettings, data["export"]), data["id"],
                      [tuple(r) for r in data["previews"]], opened, markers, loop, part,
                      {k: v for k, v in data.items() if k not in KNOWN})
        doc.defaults = project.defaults()
        return project


KNOWN = {"format", "id", "app_version", "source", "width", "height", "frames", "refine", "process", "export", "current",
         "previews", "layers", "markers", "loop", "export_range"}


def _known(kind, values: dict):
    """Ignore settings a different version added."""
    return kind(**{k: v for k, v in values.items() if k in kind.__dataclass_fields__})


def migrate(data: dict) -> dict:
    """Bring an older project up to the current format. Each format adds one step here."""
    version = data.get("format", 0)
    if version > FORMAT:
        raise CleanFrameError("This project was made by a newer version of CleanFrame.", "Update CleanFrame first.")
    if version < 2:
        data = {**data, "id": uuid.uuid4().hex, "previews": [],
                "layers": [{**x, "visible": True, "locked": False, "settings": None} for x in data["layers"]]}
    return data
