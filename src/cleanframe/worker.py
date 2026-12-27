"""The process that does the heavy work.

The interface talks to it with one JSON object per line. Keeping it separate means model loading cannot freeze the
window, a GPU driver crash cannot take the window down, and ending the process always frees the GPU.

Requests: ``{"id": 1, "op": "reconstruct", ...}``, plus ``cancel``, ``pause``, ``resume`` and ``shutdown``.
Replies carry the request's id and an ``event``: ``progress``, ``done``, ``cancelled`` or ``failed``.
A running job may also send ``event`` with a ``note`` for the user, or the frames of an area it is ``busy`` with or has
``finished``. ``progress`` has the ``stage`` and its ``fraction``, and where it is known: ``overall`` for the whole job,
``area``, ``engine``, ``frames`` as done and total, the ``size`` and ``scale`` of the work, and the card's ``memory``.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import sys
import threading
import time
import traceback
from dataclasses import asdict
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import __version__, paths
from .components.runtimes import activate
from .errors import Cancelled, CleanFrameError
from .hardware import describe, prepare_gpu_environment

log = logging.getLogger("cleanframe.worker")


def own_memory() -> int:
    """Bytes of ordinary memory that this process uses."""
    import psutil

    return psutil.Process().memory_info().rss


def gpu_memory() -> dict | None:
    """In bytes, or None without a graphics card in use. ``own`` is what this process holds."""
    torch = sys.modules.get("torch")
    if torch is None or not torch.cuda.is_available():
        return None
    try:
        free, total = torch.cuda.mem_get_info()
        return {"own": torch.cuda.memory_reserved(), "used": total - free, "total": total}
    except RuntimeError:
        return None


class Worker:
    def __init__(self, send) -> None:
        self.send = send
        self.jobs: queue.Queue = queue.Queue()
        self.pending: set[int] = set()  # Jobs received and not finished.
        self.cancelled: set[int] = set()
        self.running = threading.Event()  # Cleared while paused.
        self.running.set()
        self._engines = None
        self._shapes = None
        self.media: tuple | None = None  # The last video, as (info, index).
        self._last = 0.0
        self._measured = 0.0  # When the memory was looked at.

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
        elif op == "encoders":  # Quick, needs no graphics memory, and must not wait behind long work.
            threading.Thread(target=self._do, args=(message,), daemon=True).start()
        else:
            if op not in ("hello", "shutdown"):
                self.pending.add(message["id"])
            self.jobs.put(message)

    # -- job thread
    def run(self) -> None:
        while (message := self.jobs.get())["op"] != "shutdown":
            job = message["id"]
            self._do(message)
            self.pending.discard(job)
            self.cancelled.discard(job)
            if not self.pending:
                self.running.set()  # A pause that came too late must not hold up the next job.

    def _do(self, message: dict) -> None:
        job, started = message["id"], time.monotonic()
        try:
            result = getattr(self, "do_" + message["op"])(message, self._reporter(job)) or {}
            self.send({"id": job, "event": "done", "seconds": round(time.monotonic() - started, 2), **result})
        except Cancelled:
            self.send({"id": job, "event": "cancelled"})
        except CleanFrameError as exc:
            log.warning("Job %s: %s", message["op"], exc)
            self.send({"id": job, "event": "failed", "message": str(exc), "hint": exc.hint, "details": exc.details})
        except Exception as exc:  # The window must hear about every failure.
            log.exception("Job %s failed", message["op"])
            self.send({"id": job, "event": "failed", "message": "Something unexpected went wrong.",
                       "hint": f"{type(exc).__name__}: {exc}\n\nDetails are in {paths.logs_dir()}.",
                       "trace": traceback.format_exc()})

    def _reporter(self, job: int):
        about: dict = {}
        told = None  # The area of the last message.

        def report(stage: str, fraction: float) -> None:
            nonlocal told
            if not self.running.is_set():
                began = time.monotonic()
                self.running.wait()
                report.rested += time.monotonic() - began
            if job in self.cancelled:
                raise Cancelled
            now = time.monotonic()
            if now - self._last > 0.08 or fraction in (0.0, 1.0) or about.get("area") != told:
                self._last, told = now, about.get("area")
                if now - self._measured > 1:
                    self._measured = now
                    about["memory"], about["ram"] = gpu_memory(), own_memory()
                self.send({"id": job, "event": "progress", "stage": stage, "fraction": round(fraction, 4), **about})

        report.status, report.rested = about.update, 0.0
        report.event = lambda **data: self.send({"id": job, "event": "event", **data})
        return report

    def _open(self, source: dict):
        """The video, checked against what the window opened. The full check happens once per video."""
        from .media import probe

        changed = CleanFrameError("The original video has changed since it was opened.",
                                  "Open it again. Results of the earlier version are kept and will not be mixed up.")
        if self.media is None or self.media[0].identity() != source:
            info, index = probe(source["path"])
            if info.identity() != source:
                raise changed
            self.media = info, index
        elif not self.media[0].unchanged():
            self.media = None
            raise changed
        return self.media

    @property
    def engines(self):
        if self._engines is None:
            from .pipeline.reconstruct import Engines

            self._engines = Engines()
        return self._engines

    def _job(self, message: dict, report, project=None):
        from .pipeline.reconstruct import Job
        from .pipeline.shape import ShapeCache
        from .project import Project

        project = project or Project.load(Path(message["project"]))
        info, index = self._open(project.source)
        self._shapes = self._shapes or ShapeCache()
        return project, info, index, Job(project, info, index, self.engines, report, shapes=self._shapes)

    # -- operations
    def do_hello(self, message: dict, report) -> dict:
        """Describe the hardware and get the GPU libraries' slow first use over with."""
        info = describe()
        if "cuda" in info["devices"]:
            import torch

            # The rest takes AMD's libraries ten seconds, which nobody has to wait for to read the card's name.
            self.send({"id": message["id"], "event": "event", "hardware": info})

            try:
                with torch.inference_mode():
                    picture = torch.zeros(1, 8, 64, 64, device="cuda")
                    torch.nn.functional.conv2d(picture, torch.zeros(8, 8, 3, 3, device="cuda"), padding=1).sum().item()
            except Exception as exc:  # Say so, instead of failing at the first preview.
                log.exception("The graphics card was found but does not work")
                info["problem"] = f"The graphics card was found but does not work. {type(exc).__name__}: {exc}"
                info["devices"] = ["cpu"]
        self._hardware = info
        return {"hardware": info}

    def do_self_test(self, message: dict, report) -> dict:
        """Run every installed model on a few small frames, to know that it works rather than that it is there."""
        from .components import runtimes
        from .selftest import run

        self.do_unload(message, report)
        result = run(report)
        if folder := runtimes.active():
            runtimes.note_result(folder, result)
        return {"result": result}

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

    def do_reconstruct(self, message: dict, report) -> dict:
        """Finish ``ranges``, for all areas or the ids in ``areas``. See ``Job.run`` for ``force`` and ``quick``."""
        _, _, _, job = self._job(message, report)
        done = job.run([tuple(r) for r in message["ranges"]], areas=message.get("areas"),
                       force=message.get("force", False), quick=message.get("quick", False),
                       only=message.get("only"))
        log.info("Reconstruct %s: %s", message["ranges"], {k: v for k, v in asdict(done).items() if k != "log"})
        engine = self.engines.loaded()
        return {"summary": asdict(done), "recipes": sorted(job.found.recipes()),
                "device": self.engines.get(engine).device if engine else "",
                "diagnostics": self._diagnose("reconstruct", job, [tuple(r) for r in message["ranges"]], done,
                                              areas=message.get("areas"), quick=message.get("quick", False),
                                              records=message.get("records"))}

    def do_publish(self, message: dict, report) -> dict:
        """Save an export that was finished earlier and could not be given its name then. No picture is read,
        reconstructed or encoded: the file is named, or copied to another folder and named there."""
        from .pipeline import integrity
        from .pipeline.export import publish_kept

        finished = message["finished"]
        placed = publish_kept(Path(finished["file"]), Path(message["target"]), message.get("replace", False), report,
                              expect=finished.get("expect"), source=message.get("source", ""))
        result = dict(finished.get("result") or {})
        notes = list(result.get("notes") or [])
        if placed.name != Path(message["target"]).name:
            notes.append(f"There already was a file named “{Path(message['target']).name}”, so this one is called "
                         f"“{placed.name}”.")
        notes.append("The video had been finished and checked before and was only saved now. Nothing was "
                     "reconstructed or encoded again.")
        result.update(path=str(placed), size=placed.stat().st_size, notes=notes)
        if isinstance(result.get("integrity"), dict):  # The same record, with what has happened since.
            result["integrity"] = integrity.published(result["integrity"], placed.name,
                                                      Path(message["target"]).name, later=True)
        diagnostics = finished.get("diagnostics")
        if isinstance(diagnostics, dict) and isinstance(diagnostics.get("export"), dict):
            diagnostics = {**diagnostics, "export": {
                **diagnostics["export"], "size": result["size"], "notes": notes, "file": placed.name,
                **({"integrity": result["integrity"]} if "integrity" in result else {})}}
        more = {"summary": finished["summary"]} if finished.get("summary") else {}
        return {**more, **result, "diagnostics": diagnostics, "published_later": True}

    def _diagnose(self, kind: str, job, ranges: list, summary=None, **more) -> dict:
        """What the job did, for its report. Never the reason for a job to fail."""
        from .pipeline import diagnostics

        try:
            return diagnostics.collect(kind, job.info, job.index, ranges, job=job if summary is not None else None,
                                       summary=summary, hardware=getattr(self, "_hardware", None), **more)
        except Exception as exc:
            log.exception("The report of this job could not be made")
            return {"format": diagnostics.FORMAT, "error": f"{type(exc).__name__}: {exc}"}

    def do_export(self, message: dict, report) -> dict:
        from .pipeline.composite import Compositor
        from .pipeline.course import Course
        from .pipeline.export import PublishError, export
        from .project import Project

        for name, usual in (("status", lambda **_about: None), ("event", lambda **_data: None), ("rested", 0.0)):
            if not hasattr(report, name):  # The terminal gives a plain function.
                setattr(report, name, usual)
        project = Project.load(Path(message["project"]))
        start, stop = message.get("range") or (0, project.document.n_frames)
        n = stop - start
        report.course = course = Course(report, export=n, check=n)
        info, index = self._open(project.source)
        pixels, how = info.width * info.height, f"{project.export.encoder or info.codec} {project.export.quality}"
        course.expect_like("export", f"export {how}", pixels, n)
        course.expect_like("check", f"check {info.codec}", pixels, n)
        project, info, index, job = self._job(message, report, project)
        compositor, extra, made = None, {}, None
        if message.get("clean", True):
            if any(p.area.start < stop and start < p.area.stop for p in job.found.active()):
                made = done = job.run([(start, stop)])
                extra = {"summary": asdict(done)}
                log.info("Export needed %s", {k: v for k, v in asdict(done).items() if k != "log"})
            compositor = Compositor(job.found.pieces, strict=True)

        clock = lambda: time.monotonic() - report.rested  # noqa: E731
        marks = [clock(), 0.0]  # When writing and checking began.

        def tell(stage: str, fraction: float) -> None:
            part = "check" if stage.startswith("Checking") else "export"
            if part == "check" and not marks[1]:
                marks[1] = clock()
                report.status(blending=None, encoding=None)
            course(part, stage, fraction, frames=[round(fraction * n), n] if part == "export" else None, area="",
                   layer="", at=None, own=None)

        tell.status = report.status
        try:
            done = export(info, index, compositor, Path(message["target"]), project.export, tell,
                          (start, stop), replace=bool(message.get("replace", False)),
                          began=lambda path: report.event(partial=str(path)), recover=message.get("recover", False),
                          finished=lambda path, result: report.event(validated={"file": str(path), **result}))
        except PublishError as exc:
            # The video is finished; only its name is missing. Everything a finished export reports goes along, so
            # that saving it later has nothing to make again, and its report is the report of this work.
            kept = dict(exc.details.get("result") or {})
            exc.details = {**exc.details, **extra, "diagnostics": self._diagnose(
                "export", job, [(start, stop)], made, export=kept, records=message.get("records"))}
            raise
        if n >= 100 and done.encoder != "copy":
            course.speeds.learn(f"export {how}", pixels, (marks[1] - marks[0]) / n)
            course.speeds.learn(f"check {info.codec}", pixels, (clock() - marks[1]) / n)
        result = asdict(done)
        return {**extra, **result, "diagnostics": self._diagnose("export", job, [(start, stop)], made, export=result,
                                                                 records=message.get("records"))}

    def do_clear(self, message: dict, report) -> dict:
        """Delete results the user chose. With ``dry`` only say how much would be freed.

        ``areas`` are ids, or absent for all. With ``range`` only the runs that touch those frames go, otherwise every
        version these areas ever had. ``unused`` deletes only versions no current area uses. What another area or
        project also uses is always kept.
        """
        from .pipeline.store import delete

        _, info, _, job = self._job(message, report)
        found, library, dry = job.found, job.library, message.get("dry", False)
        chosen, video = message.get("areas"), info.fingerprint
        others = {p.recipe for p in found.pieces if chosen is not None and p.area.id not in chosen}
        mine = [p for p in found.pieces if chosen is None or p.area.id in chosen]
        if message.get("range"):
            start, stop = message["range"]
            freed, kept = 0, []
            for piece in mine:
                if piece.recipe in others:
                    kept.append("another area with the same paint and settings")
                elif users := library.users(video, piece.recipe, apart_from=job.project.id):
                    kept += users
                else:
                    for store in (piece.store, piece.drafts):
                        for entry in store.entries()[0]:
                            if entry.first < stop and start < entry.last:
                                freed += entry.size if dry else delete(entry.path)
            return {"freed": freed, "kept": sorted(set(kept))}
        used = library.recipes_of(job.project.id)
        if message.get("unused"):
            recipes = {r for rs in used.values() for r in rs} - found.recipes()
        else:
            recipes = {r for a, rs in used.items() if chosen is None or a in chosen for r in rs}
            recipes |= {p.recipe for p in mine}
        freed, kept = library.remove_recipes(video, sorted(recipes - others), job.project.id, dry=dry)
        if recipes & others:
            kept.append("another area with the same paint and settings")
        if not dry:
            for piece in mine:
                for entry in piece.drafts.entries()[0]:
                    delete(entry.path)
        return {"freed": freed, "kept": kept}

    def do_clear_temporary(self, message: dict, report) -> dict:
        """Delete temporary files, or with ``old`` the results that version 0.1 left behind."""
        import shutil

        from .pipeline.store import Library, clear_temporary, files

        dry = message.get("dry", False)
        if not message.get("old"):
            return {"freed": clear_temporary(Library(), dry=dry)}
        folder = paths.old_cache_dir()
        freed = sum(size for _, size in files(folder)) if folder.is_dir() else 0
        if not dry and folder.is_dir():
            for item in folder.iterdir():
                if item.is_dir():
                    shutil.rmtree(item, ignore_errors=True)
        return {"freed": freed}

    def do_move_results(self, message: dict, report) -> dict:
        from .pipeline.store import move_library

        move_library(paths.results_dir(), Path(message["folder"]), report)
        return {}

    def do_unload(self, message: dict, report) -> None:
        if self._engines is not None:
            self._engines.unload()


def main() -> None:
    prepare_gpu_environment()
    engine = activate()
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

    log.info("CleanFrame %s worker, AI engine: %s", __version__, engine or "from this Python environment")
    try:
        from .pipeline.store import Library, clear_temporary

        clear_temporary(None, older_than=86400)
        for path in Library().leftovers():  # Unfinished files of a worker that was stopped.
            if path.suffix == ".part" and path.stat().st_mtime < time.time() - 86400:
                path.unlink(missing_ok=True)
    except (OSError, CleanFrameError):
        log.warning("Temporary files could not be cleaned up", exc_info=True)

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
