"""Finished results for a frontend that is not written in Python.

    python cleanframe_service.py

Started by the frontend, which owns it: it ends when its input closes. It never loads PyTorch and never touches the
graphics card. Making results stays the job of ``cleanframe.worker``, whose protocol is unchanged. Looking them up,
and the file formats of projects and results, stay the job of the ``cleanframe`` package, so there is one
implementation of each.

**Protocol 1.** One JSON object per line. Requests ``{"id": n, "op": ...}``; replies ``{"id": n, "event": "done", ...}``
or ``{"id": n, "event": "failed", "message": ..., "hint": ...}``. Pixels never travel as JSON.

* ``hello`` -> ``protocol``, ``version``.
* ``open`` ``path`` -> ``info`` (a ``MediaInfo``), ``frames``, ``source`` (what a project file must name), ``cuts``.
* ``load`` ``path`` -> the project file brought up to the current format: ``data``, and ``masks`` unpacked as raw
  bitmaps in shared memory.
* ``look`` ``project`` -> matches a project with the results on disk: ``look`` (its number), ``areas``, ``pieces``,
  ``shapes`` and ``pool`` (shared memory), ``storage``. The shared memory of the last two looks is kept.
* ``pixels`` ``look``, ``frame``, ``slot`` -> writes the finished pixels of one frame into a slot of the pool, RGB, piece
  after piece: ``pieces`` as ``[number, offset, count]``, ``pending`` as ids of areas without a result here. The frontend
  owns the slots: it must not reuse one before the reply, which bounds the memory.

Pixel requests have a thread of their own, so a slow look-up never holds up playback.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import sys
import threading
from dataclasses import asdict
from multiprocessing import shared_memory
from pathlib import Path

import numpy as np

from cleanframe import __version__, paths
from cleanframe.errors import CleanFrameError
from cleanframe.media import probe
from cleanframe.pipeline.resolve import Resolution, runs_of
from cleanframe.pipeline.scenes import Scenes
from cleanframe.pipeline.shape import ShapeCache
from cleanframe.pipeline.store import Damaged, Library
from cleanframe.project import FORMAT, Project

PROTOCOL = 1
SLOTS = 8
log = logging.getLogger("cleanframe.service")


class Look:
    """One match of a project with the results, and the memory that belongs to it."""

    def __init__(self, number: int, match: Resolution) -> None:
        self.number, self.match = number, match
        self.pieces = [p for p in match.pieces if p.area.enabled and p.area.visible]
        self.memory: list[shared_memory.SharedMemory] = []
        self.shapes, self.at = None, []
        size = sum(p.region.used.size * 5 for p in self.pieces)
        if size:
            self.shapes = self._share(size)
            offset = 0
            for p in self.pieces:
                n = p.region.used.size
                np.ndarray(n, np.float32, self.shapes.buf, offset)[:] = p.region.alpha.ravel()
                np.ndarray(n, np.uint8, self.shapes.buf, offset + 4 * n)[:] = p.region.used.ravel()
                self.at.append(offset)
                offset += 5 * n
        self.slot = sum(p.count * 3 for p in self.pieces)
        self.pool = self._share(self.slot * SLOTS) if self.slot else None

    def _share(self, size: int) -> shared_memory.SharedMemory:
        self.memory.append(shared_memory.SharedMemory(create=True, size=size))
        return self.memory[-1]

    def close(self) -> None:
        for m in self.memory:
            m.close()
            m.unlink()
        self.memory = []


class Service:
    def __init__(self, send) -> None:
        self.send, self.lock = send, threading.Lock()
        self.library, self.cache = Library(), ShapeCache()
        self.media: tuple | None = None
        self.looks: list[Look] = []
        self.bad: set[Path] = set()
        self.masks: shared_memory.SharedMemory | None = None
        self.jobs: queue.Queue = queue.Queue()
        self.reads: queue.Queue = queue.Queue()

    def receive(self, message: dict) -> None:
        (self.reads if message["op"] == "pixels" else self.jobs).put(message)

    def run(self, jobs: queue.Queue) -> None:
        while (message := jobs.get()) is not None:
            try:
                self.send({"id": message["id"], "event": "done", **(getattr(self, "do_" + message["op"])(message) or {})})
            except CleanFrameError as exc:
                self.send({"id": message["id"], "event": "failed", "message": str(exc), "hint": exc.hint})
            except Exception as exc:
                log.exception("%s failed", message["op"])
                self.send({"id": message["id"], "event": "failed", "message": "Something unexpected went wrong.",
                           "hint": f"{type(exc).__name__}: {exc}"})

    # -- operations
    def do_hello(self, _message: dict) -> dict:
        return {"protocol": PROTOCOL, "version": __version__, "results": str(paths.results_dir())}

    def do_open(self, message: dict) -> dict:
        info, index = probe(message["path"])
        self.media = info, index
        cuts = Scenes(self.library.video(info.fingerprint), len(index)).cuts()
        return {"info": info.to_dict(), "frames": len(index), "source": info.identity(), "cuts": cuts}

    def do_load(self, message: dict) -> dict:
        project = Project.load(Path(message["path"]))
        layers, doc = project.document.layers, project.document
        size = doc.width * doc.height
        if self.masks:
            self.masks.close()
            self.masks.unlink()
        self.masks = shared_memory.SharedMemory(create=True, size=size * len(layers))
        for n, layer in enumerate(layers):
            np.ndarray(size, np.uint8, self.masks.buf, n * size)[:] = layer.bitmap.ravel()
        return {"data": {
            "format": FORMAT, "id": project.id, "source": project.source, "width": doc.width, "height": doc.height,
            "frames": doc.n_frames, "defaults": asdict(project.defaults()), "process": asdict(project.process),
            "export": asdict(project.export), "current": doc.current, "previews": [list(r) for r in project.previews],
            "layers": [{"id": x.id, "name": x.name, "start": x.start, "stop": x.stop, "enabled": x.enabled,
                        "visible": x.visible, "locked": x.locked,
                        "settings": asdict(x.settings) if x.settings else None} for x in layers]},
            "masks": self.masks.name}

    def do_look(self, message: dict) -> dict:
        project = Project.load(Path(message["project"]))
        doc = project.document
        match = Resolution(doc, project.defaults(), doc.n_frames, project.source["fingerprint"], self.library, self.cache,
                           project_id=project.id, bad=set(self.bad))
        look = Look(self.looks[-1].number + 1 if self.looks else 1, match)
        with self.lock:
            self.looks.append(look)
            old = self.looks[:-2]
            del self.looks[:-2]
        for x in old:
            x.close()
        areas = [{"id": a.id, "name": a.name, "enabled": a.enabled, "start": a.start, "stop": a.stop,
                  "ready": runs_of(a.ready), "damaged": a.damaged, "changed": a.changed, "blocked": a.blocked}
                 for a in match.areas()]
        sizes = {}
        for p in match.pieces:  # What the finished results of an area take up, and how they were made.
            kept = sizes.setdefault(p.area.id, {"bytes": 0, "seconds": 0.0, "scale": None, "window": None})
            for entry in p.runs.values():
                kept["bytes"] += entry.size
            if p.sizing:
                kept["scale"], kept["window"] = p.sizing.get("scale"), p.sizing.get("window")
        return {"look": look.number, "areas": areas, "empty": match.empty, "made": sizes,
                "pieces": [{"area": p.area.id, "x": p.region.tight.x, "y": p.region.tight.y, "w": p.region.tight.w,
                            "h": p.region.tight.h, "count": p.count, "at": at,
                            "crop": [p.region.rect.x, p.region.rect.y, p.region.rect.w, p.region.rect.h]}
                           for p, at in zip(look.pieces, look.at, strict=True)],
                "shapes": look.shapes.name if look.shapes else "", "pool": look.pool.name if look.pool else "",
                "slot": look.slot, "slots": SLOTS, "cuts": match.cuts}

    def do_pixels(self, message: dict) -> dict:
        with self.lock:
            look = next((x for x in self.looks if x.number == message["look"]), None)
            if look is None:
                raise CleanFrameError("These results are out of date.")
            i, offset = message["frame"], message["slot"] * look.slot
            here, pending = [], []
            for n, p in enumerate(look.pieces):
                if not p.active(i):
                    continue
                try:
                    pixels = p.pixels(i)
                except Damaged as exc:
                    self.bad.add(exc.args[0])
                    pixels = None
                if pixels is None:
                    pending.append(p.area.id)
                    continue
                np.ndarray(p.count * 3, np.uint8, look.pool.buf, offset)[:] = pixels.ravel()
                here.append([n, offset, p.count])
                offset += p.count * 3
        return {"pieces": here, "pending": sorted(set(pending))}


def main() -> None:
    # Libraries may print, which would corrupt the protocol.
    channel = os.fdopen(os.dup(1), "w", encoding="utf-8", newline="\n")
    os.dup2(2, 1)
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    lock = threading.Lock()

    def send(message: dict) -> None:
        with lock:
            channel.write(json.dumps(message, separators=(",", ":")) + "\n")
            channel.flush()

    service = Service(send)
    threads = [threading.Thread(target=service.run, args=(q,)) for q in (service.jobs, service.reads)]
    for t in threads:
        t.start()
    for line in sys.stdin:
        service.receive(json.loads(line))
    service.jobs.put(None)
    service.reads.put(None)
    for t in threads:
        t.join()
    for look in service.looks:
        look.close()
    if service.masks:
        service.masks.close()
        service.masks.unlink()


if __name__ == "__main__":
    main()
