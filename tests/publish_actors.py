"""Processes that each finish an export under the same name, for test_export_publish.py."""

from __future__ import annotations

import os
from pathlib import Path

# ``reserve``: no step of the system that takes a name only if it is free, as on storage without links. Since
# 0.4.0-preview.4 that is a copy into a new file, on every system; the audited version had it only outside Windows.
WAYS = ["rename", "reserve"] if os.name == "nt" else ["renameat2", "link", "reserve"]


def limit(way: str, patch=setattr) -> None:
    """Leave only this way of taking a name. ``renameat2`` and ``rename`` are what the system does first anyway.
    Works with the audited version too, which knew only links and a fallback."""
    import cleanframe.pipeline.export as exporter

    if way in ("link", "reserve") and hasattr(exporter, "_rename_new"):
        patch(exporter, "_rename_new", lambda *_a: False)
    if way == "reserve" and hasattr(exporter, "_atomic"):
        patch(exporter, "_atomic", lambda *_a: False)
    elif way == "reserve":  # The audited version: as on a file system without links.
        def no_links(*_a, **_k):
            raise PermissionError(1, "Operation not permitted")

        patch(os, "link", no_links)


def publisher(folder: str, name: str, target: str, said, gate, way: str) -> None:
    import cleanframe.pipeline.export as exporter

    limit(way)
    partial = Path(folder) / f"{name}.exporting-x.mp4"
    partial.write_bytes(name.encode() * 500)
    gate.wait(60)
    try:
        said.put((name, str(exporter._publish(partial, Path(target), False)), ""))
    except BaseException as exc:
        said.put((name, "", repr(exc)))
    said.close()
    said.join_thread()
