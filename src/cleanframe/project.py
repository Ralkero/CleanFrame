"""Saving an edit: what to remove, how, and how to export. The source video is referenced, never changed.

A project is a zip holding ``project.json`` and one PNG per mask. The same file is how the interface hands work to
the inference process.
"""

from __future__ import annotations

import json
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2
import numpy as np

from . import __version__
from .errors import CleanFrameError
from .masks import MaskDocument, RefineSettings, StaticMask

FORMAT = 1


@dataclass
class ProcessSettings:
    backend: str = "propainter"
    device: str = "auto"
    context: float = 1.0
    window: int = 0  # 0 lets CleanFrame decide.
    vram_limit_gb: float = 0.0  # 0 means no limit beyond what is free.
    ram_limit_gb: float = 0.0


@dataclass
class ExportSettings:
    encoder: str = ""  # Empty matches the source.
    quality: str = "high"
    keep_subtitles: bool = True


@dataclass
class Project:
    source: dict
    size: tuple[int, int]
    document: MaskDocument
    refine: RefineSettings = field(default_factory=RefineSettings)
    process: ProcessSettings = field(default_factory=ProcessSettings)
    export: ExportSettings = field(default_factory=ExportSettings)

    def save(self, path: Path) -> None:
        doc = self.document
        data = {
            "format": FORMAT,
            "app_version": __version__,
            "source": self.source,
            "width": doc.width, "height": doc.height, "frames": doc.n_frames,
            "refine": asdict(self.refine), "process": asdict(self.process), "export": asdict(self.export),
            "current": doc.current,
            "layers": [{"id": x.id, "kind": x.kind, "name": x.name, "start": x.start, "stop": x.stop,
                        "enabled": x.enabled, "mask": f"masks/{x.id}.png"} for x in doc.layers],
        }
        partial = path.with_name(path.name + ".part")
        with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("project.json", json.dumps(data, indent=1))
            for x in doc.layers:
                z.writestr(f"masks/{x.id}.png", cv2.imencode(".png", x.bitmap)[1].tobytes())
        partial.replace(path)

    @classmethod
    def load(cls, path: Path) -> Project:
        try:
            with zipfile.ZipFile(path) as z:
                data = migrate(json.loads(z.read("project.json")))
                doc = MaskDocument(data["width"], data["height"], data["frames"])
                doc.layers = []
                for x in data["layers"]:
                    if x["kind"] != "static":
                        raise CleanFrameError(f"This project uses “{x['kind']}” masks, which this version of "
                                              "CleanFrame does not support.", "Update CleanFrame and try again.")
                    bitmap = cv2.imdecode(np.frombuffer(z.read(x["mask"]), np.uint8), cv2.IMREAD_GRAYSCALE)
                    if bitmap is None or bitmap.shape != (doc.height, doc.width):
                        raise ValueError("mask does not match the video size")
                    doc.layers.append(StaticMask(name=x["name"], start=x["start"], stop=x["stop"],
                                                 enabled=x["enabled"], id=x["id"], bitmap=bitmap))
                doc.current = min(data.get("current", 0), len(doc.layers) - 1)
        except (OSError, KeyError, ValueError, TypeError, zipfile.BadZipFile) as exc:
            raise CleanFrameError(f"“{Path(path).name}” is not a readable CleanFrame project.",
                                  f"Details: {exc}") from exc
        return cls(data["source"], (doc.width, doc.height), doc, _known(RefineSettings, data["refine"]),
                   _known(ProcessSettings, data["process"]), _known(ExportSettings, data["export"]))


def _known(kind, values: dict):
    """Ignore settings a different version added."""
    return kind(**{k: v for k, v in values.items() if k in kind.__dataclass_fields__})


def migrate(data: dict) -> dict:
    """Bring an older project up to the current format. Each future format adds one step here."""
    if data.get("format", 0) > FORMAT:
        raise CleanFrameError("This project was made by a newer version of CleanFrame.", "Update CleanFrame first.")
    return data
