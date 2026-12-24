"""The process that does the heavy work.

The interface talks to it with one JSON object per line. Keeping it separate means model loading cannot freeze the
window, a GPU driver crash cannot take the window down, and ending the process always frees the GPU.

Requests: ``{"id": 1, "op": "reconstruct", ...}``, plus ``cancel``, ``pause``, ``resume`` and ``shutdown``.
Replies carry the request's id and an ``event``: ``progress``, ``done``, ``cancelled`` or ``failed``.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import threading
import time
import traceback
from dataclasses import asdict
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import paths
from .errors import Cancelled, CleanFrameError
from .hardware import describe, prepare_gpu_environment

log = logging.getLogger("cleanframe.worker")


class Worker:
    def __init__(self, send) -> None:
        self.send = send
        self.jobs: queue.Queue = queue.Queue()
        self.pending: set[int] = set()  # Jobs received and not finished.
        self.cancelled: set[int] = set()
        self.running = threading.Event()  # Cleared while paused.
        self.running.set()
        self.backend = None
        self.media: dict[str, tuple] = {}
        self._last = 0.0

    # -- control thread
    def receive(self, message: dict) -> None:
        op = message["op"]
        if op == "cancel":
            self.cancelled.update(self.pending)  # Also jobs still waiting for their turn.
            self.running.set()
        elif op == "pause":
            self.running.clear()
        elif op == "resume":
            self.running.set()
        else:
            if op not in ("hello", "shutdown"):
                self.pending.add(message["id"])
            self.jobs.put(message)

    # -- job thread
    def run(self) -> None:
        while (message := self.jobs.get())["op"] != "shutdown":
            job = message["id"]
            started = time.monotonic()
            try:
                result = getattr(self, "do_" + message["op"])(message, self._reporter(job)) or {}
                self.send({"id": job, "event": "done", "seconds": round(time.monotonic() - started, 2), **result})
            except Cancelled:
                self.send({"id": job, "event": "cancelled"})
            except CleanFrameError as exc:
                log.warning("Job %s: %s", message["op"], exc)
                self.send({"id": job, "event": "failed", "message": str(exc), "hint": exc.hint})
            except Exception as exc:  # The window must hear about every failure.
                log.exception("Job %s failed", message["op"])
                self.send({"id": job, "event": "failed", "message": "Something unexpected went wrong.",
                           "hint": f"{type(exc).__name__}: {exc}\n\nDetails are in {paths.logs_dir()}.",
                           "trace": traceback.format_exc()})
            self.pending.discard(job)
            self.cancelled.discard(job)
            if not self.pending:
                self.running.set()  # A pause that came too late must not hold up the next job.

    def _reporter(self, job: int):
        def report(stage: str, fraction: float) -> None:
            self.running.wait()
            if job in self.cancelled:
                raise Cancelled
            now = time.monotonic()
            if now - self._last > 0.08 or fraction in (0.0, 1.0):
                self._last = now
                self.send({"id": job, "event": "progress", "stage": stage, "fraction": round(fraction, 4)})

        return report

    def _open(self, source: dict):
        from .media import probe

        key = f"{source['path']}|{source['mtime_ns']}|{source['size']}"
        if key not in self.media:
            info, index = probe(source["path"])
            if info.identity() != source:
                raise CleanFrameError("The original video has changed since it was opened.", "Open it again.")
            self.media = {key: (info, index)}
        return self.media[key]

    def _backend(self, backend_id: str):
        from .backends import create

        if self.backend is None or self.backend.id != backend_id:
            if self.backend is not None:
                self.backend.unload()
            self.backend = create(backend_id)
        return self.backend

    @staticmethod
    def _device(wanted: str, backend) -> str:
        if wanted == "auto":
            return "cuda" if "cuda" in backend.devices and not backend.unavailable_reason("cuda") else "cpu"
        return wanted if wanted in backend.devices else "cpu"

    # -- operations
    def do_hello(self, message: dict, report) -> dict:
        """Describe the hardware and get the GPU libraries' slow first use over with."""
        info = describe()
        if "cuda" in info["devices"]:
            import torch

            with torch.inference_mode():
                picture = torch.zeros(1, 8, 64, 64, device="cuda")
                torch.nn.functional.conv2d(picture, torch.zeros(8, 8, 3, 3, device="cuda"), padding=1).sum().item()
        return {"hardware": info}

    def do_engines(self, message: dict, report) -> dict:
        from .backends import BACKENDS, create

        out = {}
        for backend_id in BACKENDS:
            backend = create(backend_id)
            out[backend_id] = {d: backend.unavailable_reason(d) for d in backend.devices}
        return {"engines": out}

    def do_encoders(self, message: dict, report) -> dict:
        from .media.writer import ENCODERS, supports

        return {"encoders": [e.id for e in ENCODERS if supports(e.id, message["pix_fmt"], tuple(message["size"]))]}

    def do_install_model(self, message: dict, report) -> dict:
        from .models import install

        install(message["model"], lambda f: report("Downloading", f))
        return {"model": message["model"]}

    def do_reconstruct(self, message: dict, report) -> dict:
        from .pipeline.reconstruct import reconstruct
        from .project import Project

        project = Project.load(Path(message["project"]))
        info, index = self._open(project.source)
        backend = self._backend(project.process.backend)
        device = self._device(project.process.device, backend)
        store = reconstruct(project, info, index, backend, device, message["start"], message["stop"], report)
        meta = store.meta()
        return {"store": str(store.folder), "device": device, "range": meta["range"],
                "scale": meta.get("lowest_scale", 1.0)}

    def do_export(self, message: dict, report) -> dict:
        from .pipeline.composite import Compositor
        from .pipeline.export import export
        from .pipeline.plan import MaskTimeline
        from .pipeline.store import ResultStore
        from .project import Project

        project = Project.load(Path(message["project"]))
        info, index = self._open(project.source)
        compositor, extra = None, {}
        if message.get("clean", True):
            extra = self.do_reconstruct({**message, "start": 0, "stop": len(index)}, report)
            timeline = MaskTimeline(project.document, project.refine)
            compositor = Compositor(timeline, ResultStore(Path(extra["store"])))
        result = export(info, index, compositor, Path(message["target"]), project.export, report)
        return {**extra, **asdict(result)}

    def do_unload(self, message: dict, report) -> None:
        if self.backend is not None:
            self.backend.unload()


def main() -> None:
    prepare_gpu_environment()
    # Libraries print to stdout, which would corrupt the protocol. Keep the real one and send prints to stderr.
    channel = os.fdopen(os.dup(1), "w", encoding="utf-8", newline="\n")
    os.dup2(2, 1)
    # On Windows, a library that looks at standard input while it is being read waits until the next message arrives.
    # numpy's libraries do that as they load, so read from a private copy and leave nothing on the real one.
    requests = os.fdopen(os.dup(0), encoding="utf-8")
    nothing = os.open(os.devnull, os.O_RDONLY)
    os.dup2(nothing, 0)
    os.close(nothing)
    lock = threading.Lock()

    def send(message: dict) -> None:
        with lock:
            channel.write(json.dumps(message) + "\n")
            channel.flush()

    handler = RotatingFileHandler(paths.logs_dir() / "worker.log", maxBytes=1 << 20, backupCount=2, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[handler],
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    try:
        from .pipeline.store import prune

        prune(paths.cache_dir())
    except OSError:
        log.warning("Old results could not be cleaned up", exc_info=True)

    worker = Worker(send)
    thread = threading.Thread(target=worker.run, name="jobs", daemon=True)
    thread.start()
    for line in requests:
        if line.strip():
            worker.receive(json.loads(line))
    # The window closed or died: stop at once rather than keep the GPU busy for nobody.
    worker.receive({"op": "cancel"})
    worker.jobs.put({"op": "shutdown"})
    thread.join(timeout=5)
    os._exit(0)


if __name__ == "__main__":
    main()
