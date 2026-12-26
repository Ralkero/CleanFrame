"""Previews, exports and what is finished. The queue does the work; this decides what goes in and what comes of it."""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from ..backends.registry import BACKENDS
from ..components import runtimes
from ..desk import previews
from ..desk.opening import usable
from ..desk.queue import DONE, FAILED, KINDS, OVER, PAUSED, RUNNING, STOPPED, STOPPING, WAITING, Queue, Task
from ..desk.results import FULL, PART, Found, Results
from ..desk.words import clock
from ..project import ExportSettings
from .canvas import BUSY
from .canvas import FAILED as BROKEN

LENGTHS = (1.0, 2.0, 3.0, 5.0, 10.0)


def size_text(size: float) -> str:
    return f"{size / 1e9:.2f} GB" if size >= 1e9 else f"{size / 1e6:.1f} MB"


def span_text(seconds: float) -> str:
    """For times that are estimates or long."""
    s = round(seconds)
    h, m = s // 3600, s // 60 % 60
    return f"{h} h {m:02d} min" if h else f"{m} min {s % 60:02d} s" if m else f"{s} s"


class Work(QObject):
    changed = Signal()  # What is finished, or the previews.
    queueChanged = Signal()  # noqa: N815
    progressed = Signal()

    def __init__(self, studio, engine, folder: Path) -> None:
        super().__init__()
        self.s, self.engine, self.folder = studio, engine, folder
        self.queue = Queue(engine, folder)
        self.results = Results()
        self.found = Found()
        self.previews: list[tuple[int, int]] = []  # Every range that was previewed, oldest first.
        self.preview: tuple[int, int] | None = None  # The one that was made last.
        self.trouble: dict[str, list[tuple[int, int]]] = {}  # Area to where it failed last.
        self.report = ""  # What the last preview did, until something changes.
        self.last_export = ""
        self.exports: ExportSettings | None = None  # As in the project.
        self._soon = QTimer(self, singleShot=True, interval=300, timeout=self.check)
        self._clock = QTimer(self, interval=1000)
        self._clock.timeout.connect(self.progressed)
        self._shown = None  # What the timeline says about the render.
        self.progressed.connect(self._moved)
        self.results.found.connect(self._found)
        self.results.damaged.connect(self._damaged)
        q = self.queue
        q.changed.connect(self._queue_changed)
        q.progressed.connect(self.progressed)
        q.finished.connect(self._finished)
        q.news.connect(self._news)

    def open(self, project) -> None:
        self.found, self.trouble, self.report, self.last_export = Found(), {}, "", ""
        self.previews = [tuple(r) for r in project.previews if r[1] <= len(self.s.index)] if project else []
        self.preview = self.previews[-1] if self.previews else None
        self.exports = project.export if project else None
        self.results.bad.clear()
        self.changed.emit()

    def close(self) -> None:
        self._clock.stop()
        self.results.close()  # Finishes a recovery copy that is being written.

    # -- what is finished
    def check(self) -> int:
        """Look up results for the project as it is now. The answer arrives at ``_found``."""
        if self.s.info is None:
            return 0
        return self.results.ask(self.s.project(), self.s.session.file if self.s.dirty else None)

    def document_changed(self, dirty: bool = True) -> None:
        self.report = ""
        if dirty:
            self.s.dirty = True
        self.check()
        before = self.misfit()
        self.queue.compare(self.s.project_id, self.s.edit.document)
        now = self.misfit()
        if before and before != now:
            for n in [n["id"] for n in self.s._notices if n["text"] == before]:
                self.s.dismiss(n)
        if now and not before:
            self.s.say(now, action="undo", button="Undo", kind="warn")
        self.s.told.emit()

    def _found(self, found: Found) -> None:
        if self.s.index is None or (found.overall is not None and len(found.overall) != len(self.s.index)):
            return
        if found.error and found.error != self.found.error:
            self.s.problem("Results are not available", found.error)
        self.found = found
        self.s.player.set_compositor(found.compositor)
        self.s.edit.refresh()
        self.s.line.canvas_changed.emit()
        self.changed.emit()
        play = self.s.play
        if play.after and found.number >= play.after:
            play.after = 0
            play.play()
        elif not play.playing:
            self.s.player.show_frame(play.position)

    def _damaged(self, _path: str) -> None:
        self.s.say("Part of a finished result is damaged. Preview again to repair it; the rest is kept.",
                   action="preview", button="Preview", kind="warn")
        self.check()

    def has_results(self, area: str) -> bool:
        state = self.found.areas.get(area)
        return bool(state and state.done)

    def here(self) -> tuple[int, int] | None:
        """The preview under the playhead."""
        return previews.under(self.previews, self.s.play.position)

    # -- where something is going on, for the timeline and the list
    def _mine(self, *states: str) -> list[Task]:
        return [t for t in self.queue.tasks if t.state in states and t.project_id == self.s.project_id]

    def at_work(self) -> tuple[set[str], set[str]]:
        """Areas that are being made, and areas whose last attempt failed."""
        return {a for t in self._mine(RUNNING, PAUSED, STOPPING) for a in t.busy}, set(self.trouble)

    def at_work_frames(self) -> tuple[dict, dict, dict]:
        """By area: what is being made, what waits, and what failed."""
        busy = {a: [r] for t in self._mine(RUNNING, PAUSED, STOPPING) for a, r in t.busy.items()}
        waiting: dict[str, list] = {}
        for t in self._mine(WAITING, RUNNING, PAUSED):
            for layer in self.s.edit.document.used_layers():
                if t.kind == "export" or (t.areas is not None and layer.id not in t.areas):
                    continue
                flags = self.found.areas.get(layer.id)
                for a, b in t.ranges:
                    a, b = max(a, layer.start), min(b, layer.stop)
                    if a < b and (flags is None or not flags.ready[a:b].all()):
                        waiting.setdefault(layer.id, []).append((a, b))
        failed = {a: list(spans) for a, spans in self.trouble.items()}
        for state in self.found.areas.values():
            if state.damaged:
                failed.setdefault(state.id, []).extend(state.damaged)
        return busy, waiting, failed

    def render(self) -> tuple[str, str] | None:
        """The area on the timeline that is being made, and what its bar says meanwhile."""
        t = next(iter(self._mine(RUNNING, PAUSED, STOPPING)), None)
        if t is None or not t.about.get("layer"):
            return None
        return t.about["layer"], f"{t.about['area']}  ·  " + {PAUSED: "paused", STOPPING: "stopping"}.get(
            t.state, "rendering")

    def render_at(self) -> int:
        """The frame that is being made, or -1."""
        t = next(iter(self._mine(RUNNING, PAUSED, STOPPING)), None)
        at = t.about.get("at") if t is not None and t.about.get("layer") else None
        return -1 if at is None else at

    def _moved(self) -> None:
        line = getattr(self.s, "line", None)
        if line is None:
            return
        line.renderChanged.emit()
        if (now := self.render()) != self._shown:
            self._shown = now
            line.canvas_changed.emit()

    def misfit(self) -> str:
        """Said while something is rendered that an edit has made useless, long before it is done."""
        for t in self._mine(RUNNING, PAUSED):
            if t.edited and t.kind not in ("export", "frame"):  # Those give what was asked for, whatever comes after.
                names = " and ".join(f"“{n}”" for n in t.edited)
                return (f"The running render does not include your last change to {names}, so what it still makes will "
                        "not show. Undo the change, or stop the render and preview again.")
        return ""

    def marks(self) -> list[tuple[int, int, int]]:
        busy, _, failed = self.at_work_frames()
        return [(a, b, BROKEN) for spans in failed.values() for a, b in spans] + \
            [(a, b, BUSY) for spans in busy.values() for a, b in spans]

    # -- asking for work
    def ready_for(self, layers: list) -> bool:
        """Whether everything these areas need is installed. Offers to install what is missing."""
        for layer in layers:
            engine = self.s.edit.document.settings_of(layer).backend
            if BACKENDS[engine].model_id and not usable(engine):
                self.s.say(f"“{layer.name}” uses {BACKENDS[engine].name}, which is not installed.",
                           action="components", button="Open AI components", kind="warn")
                return False
        return True

    def why_not(self) -> str:
        """Why nothing can be previewed right now. Empty if it can."""
        doc = self.s.edit.document
        if doc is None:
            return "Open a video first"
        if not doc.used_layers():
            return "Nothing is painted yet"
        return ""

    def _layers(self, one: bool) -> list:
        """The areas that would be worked on, after saying what is wrong if there are none."""
        doc = self.s.edit.document
        if not doc.used_layers():
            self.s.say("Nothing is painted yet. Paint over the text or object that should disappear, outlines and "
                       "shadows included.", action="tool.brush", button="Take the brush")
            return []
        layer = doc.layer
        if not one:
            return doc.used_layers()
        if layer.is_empty():
            self.s.say(f"“{layer.name}” has no paint yet.", action="tool.brush", button="Take the brush")
        elif not layer.enabled:
            self.s.say(f"“{layer.name}” is switched off.", action="area.on", button="Switch on")
        return [layer] if layer.enabled and not layer.is_empty() else []

    @Slot(str, bool, bool)
    def start(self, what: str, one: bool = False, force: bool = False) -> None:
        """``clip`` around the playhead, ``frame``, ``loop`` range, ``part`` that is exported, ``area`` for its whole
        time, ``previews`` that exist already, or ``rest`` of the video. ``one`` means only the selected area."""
        layers = self._layers(one) if self.s.info else []
        if not layers or not self.ready_for(layers):
            return
        index, here = self.s.index, self.s.play.position
        kind = {"frame": "frame", "rest": "rest"}.get(what, "again" if force else "preview")
        if what == "frame":
            ranges = [(here, here + 1)]
        elif what == "loop":
            if not self.s.loop:
                return self.s.say("Drag with Shift in the ruler to choose a range first.")
            ranges = [self.s.loop]
        elif what == "part":
            ranges = [self.s.part or (0, len(index))]
        elif what == "area":
            ranges = [(self.s.edit.document.layer.start, self.s.edit.document.layer.stop)]
        elif what == "rest":
            ranges = [(0, len(index))]
        elif what == "previews" and self.previews:
            ranges = list(self.previews)
        else:
            ranges = [previews.clip(index, here, self.s.prefs.get("clip"), layers, self.previews)]
        ranges = previews.limited(ranges, layers)
        if not ranges:
            layer = layers[0]
            return self.s.say(f"“{layer.name}” is only active from {clock(index.time(layer.start))} to "
                              f"{clock(index.time(layer.stop))}." if len(layers) == 1 else
                              "No area is active in this part of the video.", action="area.goto", button="Go there")
        if kind != "rest" and not force and self.found.areas and all(
                not self.found.missing_of(a, b, [x.id for x in layers]) for a, b in ranges) and what != "frame":
            self.report = "Everything here is finished already, so nothing had to be made."
            self._remember(ranges)
            self.check()
            self._show(ranges)
            return self.s.told.emit()
        t = index.time
        place = (f"frame {here + 1}" if kind == "frame" else "" if kind == "rest" else f"{len(ranges)} places"
                 if len(ranges) > 1 else f"{clock(t(ranges[0][0]))} – {clock(t(ranges[0][1]))}")
        whose = f"“{layers[0].name}”" if one else ""
        title = ", ".join(p for p in (f"{KINDS[kind]} {place}".strip(), whose) if p)
        self._add(Task(kind, title, self.s.project_id, Path(self.s.info.path).name,
                       areas=[x.id for x in layers] if one else None, ranges=ranges, force=force))

    def _add(self, task: Task) -> None:
        q = self.queue
        if q.held and q.held.startswith("The processing engine"):
            q.held = ""
        before = len(q.tasks)
        added = q.add(task, self.s.project())
        if len(q.tasks) == before:
            return self.s.say("This is already in the queue." if added.state == WAITING else
                              "This is being made right now.")
        self.trouble = {}
        if task.kind == "frame":  # A quick look should not wait behind long work.
            for _ in range(len(q.waiting())):
                q.move(task.id, -1)
        if task.state == WAITING and q.running():
            self.s.say(f"Added to the queue: {task.title}", action="queue", button="Show")

    def export(self, target: str, settings: ExportSettings, clean: bool, span: tuple[int, int] | None = None,
               replace: bool = False) -> None:
        """``span``: only these frames. ``replace``: the user agreed to replace a file that is there."""
        self.exports, self.s.dirty = settings, True
        project = self.s.project()
        t = self.s.index.time
        only = f", {clock(t(span[0]))} – {clock(t(span[1]))}" if span else ""
        self.queue.tasks = [t for t in self.queue.tasks if not (t.state in OVER and t.target == target)]
        self._add(Task("export", f"Export “{Path(target).name}”{only}", project.id, Path(self.s.info.path).name,
                       ranges=[span or (0, len(self.s.index))], target=target, clean=clean, replace=replace))

    def targets(self) -> list[str]:
        """Where exports that are not done yet will be saved."""
        return [t.target for t in self.queue.tasks if t.kind == "export" and t.state not in OVER]

    # -- what comes back
    def _news(self, task: Task, message: dict) -> None:
        if task.project_id != self.s.project_id:
            return
        if "busy" in message:
            self.s.edit.refresh()
            self.s.line.canvas_changed.emit()
        elif "note" not in message and not self._soon.isActive():
            self._soon.start()  # Finished runs can be looked at while the rest is still being made.

    def _remember(self, ranges: list) -> None:
        self.previews = previews.added(self.previews, ranges)
        self.preview = next((r for r in ranges if r[0] <= self.s.play.position < r[1]), ranges[0])
        self.s.dirty = True

    def _show(self, ranges: list) -> None:
        """Play what was made, if the user is still there. Whoever moved on is only told."""
        play, prefs = self.s.play, self.s.prefs
        here = next((r for r in ranges if r[0] <= play.position < r[1]), None)
        if here is None or play.playing or self.s.edit.stroking or self.s.tools.doing:
            self.s.say("The preview is ready.", action="preview.watch", button="Watch", kind="done")
        elif prefs.get("autoplay"):
            if self.s.view.mode == "original":
                self.s.view.setProperty("compare", "cleaned")
            play.seek(here[0])
            play.after = self.results.asked  # Not before the results are known, or it would begin with the original.

    @Slot()
    def watch(self) -> None:
        if self.preview:
            self.s.play.seek(self.preview[0])
            self.s.play.play()

    def _finished(self, task: Task) -> None:
        self.results.bad.clear()  # The job repaired damaged files, and a repaired one can have the same name.
        mine = task.project_id == self.s.project_id and self.s.info is not None
        if mine:
            self.trouble = {a: [r] for a, r in task.busy.items()} if task.state == FAILED else {}
        if task.state == DONE and task.kind == "export":
            self.last_export = task.reply["path"]
            self.s.say(f"Saved “{Path(task.reply['path']).name}”. {previews.exported(task.reply, clock)}",
                       action="export.reveal", button="Show in folder", kind="done", stay=True)
        elif task.state == DONE and mine:
            if task.kind == "frame":
                self.check()
            else:
                if task.kind != "rest":
                    self._remember(task.ranges)
                self.check()
                if task.outdated:
                    self.s.say(f"{task.outdated}. The result was kept, but it is not what you see now. Preview "
                               "again, or undo.", action="preview", button="Preview", kind="warn")
                elif task.kind == "rest":
                    self.s.say("The whole video is clean. Export it when you are happy with it.", action="export",
                               button="Export", kind="done")
                else:
                    self._show(task.ranges)
            loops = task.kind != "rest" and self.s.prefs.get("loop") == "preview" and self.s.prefs.get("autoplay")
            self.report = previews.report(task.reply, task.kind == "frame", loops)
        elif task.state == DONE:
            self.s.say(f"Finished for “{task.video}”: {task.title}", kind="done")
        elif task.state == FAILED:
            self.s.say(f"{task.title} did not work. {task.error} {task.hint}".strip(), action=f"queue.retry {task.id}",
                       button="Try again", kind="error", stay=True)
        elif task.state == STOPPED:
            self.s.say("Stopped. Finished work was kept, so starting again continues from there.",
                       action=f"queue.retry {task.id}", button="Continue")
        if mine and task.state != DONE:
            self.check()
        self.s.told.emit()

    def _queue_changed(self) -> None:
        running = self.queue.running()
        if running and not self._clock.isActive():
            self._clock.start()
        elif not running:
            self._clock.stop()
        if self.s.edit.document:
            self.s.edit.refresh()
            self.s.line.canvas_changed.emit()
        self.queueChanged.emit()
        self.progressed.emit()

    @Slot(str, str)
    def act(self, what: str, key: str = "") -> None:
        q, task = self.queue, self.queue.find(key)
        match what:
            case "pause":
                q.pause()
            case "resume":
                q.resume()
            case "cancel":
                q.cancel()
            case "cancel all":
                q.cancel_all()
            case "remove":
                q.remove(key)
            case "up" | "down":
                q.move(key, -1 if what == "up" else 1)
            case "retry":
                self.trouble = {}
                if q.held:
                    self.engine.start()
                q.retry(key)
            case "refresh" if task:
                q.refresh(task, self.s.project())
            case "clear":
                q.clear_history()
            case "release":
                self.engine.start()
                q.release()
            case "go" if task and task.ranges and task.project_id == self.s.project_id:
                self.s.play.seek(task.ranges[0][0])
            case "reveal" if task:
                self.s.reveal(task.target)

    # -- clearing
    def clear(self, what: str, then=lambda: None) -> None:
        """Ask how much would be freed, get the user's agreement, then delete. ``what``: ``area``, ``area here``,
        ``here``, ``project``, ``unused``, ``temporary`` or ``old``."""
        if self.queue.running() or self.engine is None or self.engine.busy():
            return self.s.say("Results can be cleared when nothing is running. Wait for it, or stop it first.")
        doc = self.s.edit.document
        name, here = doc.layer.name if doc else "", self.here() if doc else None
        if what.endswith("here") and not here:
            return self.s.say("Move the playhead into a preview first.", action="preview.previous", button="Previous")
        if doc and what.startswith("area") and self.s.edit.locked():
            return
        text = {"area": f"Delete all finished results of “{name}”, in the whole video and including earlier versions?",
                "area here": f"Delete the results of “{name}” in this preview?",
                "here": "Delete the results of all areas in this preview?",
                "project": "Delete all finished results of this project, including earlier versions?",
                "unused": "Delete results of earlier paint and settings? Undo will then have to make them again.",
                "temporary": "Delete temporary files? Finished results are not affected.",
                "old": "Delete the results that version 0.1 left behind?"}[what]
        if what in ("temporary", "old"):
            op, options = "clear_temporary", {"old": what == "old"}
        else:
            path = self.folder / "clear.cleanframe"
            self.s.project()._write(path)
            op, options = "clear", {"project": str(path), "unused": what == "unused"}
            if what.startswith("area"):
                options["areas"] = [doc.layer.id]
            if what.endswith("here"):
                options["range"] = here

        def failed(message: str, hint: str) -> None:
            self.s.problem("Not cleared", f"{message}\n\n{hint}")
            self.queue.next()

        def cleared(reply: dict) -> None:
            self.results.bad.clear()
            if what == "here":
                self.previews = [r for r in self.previews if r != here]
            elif what == "project":
                self.previews = []
            self.preview = self.preview if self.preview in self.previews else None
            self.report = ""
            self.check()
            self.s.say(f"Freed {size_text(reply['freed'])}.")
            self.queue.next()
            then()

        def measured(reply: dict) -> None:
            kept = (f"Results that are also used elsewhere are kept: {', '.join(reply['kept'])}."
                    if reply.get("kept") else "")
            if not reply["freed"]:
                self.s.say(f"There is nothing to clear. {kept}".strip())
                return self.queue.next()
            detail = f"This frees about {size_text(reply['freed'])} and cannot be undone."
            if what not in ("temporary", "old"):
                detail += f" What you still need would have to be made again.\n\n{kept}"
            if self.s.dialogs.ask("Clear results?", text, "Delete", detail=detail.strip()):
                self.engine.request(op, **options, done=cleared, failed=failed)
            else:
                self.queue.next()

        self.engine.request(op, **options, dry=True, done=measured, failed=failed)

    # -- for QML
    def _tasks(self) -> list[dict]:
        out = []
        for t in self.queue.tasks:
            mine = t.project_id == self.s.project_id
            out.append({"id": t.id, "kind": t.kind, "title": t.title, "state": t.state, "mine": mine,
                        "video": "" if mine else t.video, "areas": ", ".join(t.names),
                        "engines": ", ".join(BACKENDS[e].name for e in t.engines), "outdated": t.outdated,
                        "error": f"{t.error} {t.hint}".strip(), "took": span_text(t.worked()) if t.ended else "",
                        "reused": self._reused(t), "over": t.state in OVER, "note": t.note,
                        "refreshable": bool(t.outdated and t.state == WAITING and mine)})
        return out

    @staticmethod
    def _reused(t: Task) -> str:
        s = t.reply.get("summary") if t.state == DONE else None
        if not s:
            return ""
        return f"{s['frames_rendered']:,} frames made, {s['frames_reused']:,} reused"

    def _progress(self) -> dict:
        t = self.queue.running()
        if t is None:
            return {"on": False, "stage": "", "overall": 0.0, "left": "", "rows": [], "title": "", "paused": False,
                    "stopping": False, "short": "", "engine": ""}
        a, now, paused = t.about, time.monotonic(), t.state == PAUSED
        worked = t.worked(now) - ((now - self.queue._paused_at) if paused else 0)
        left = None if paused else t.pace.left(worked)
        rows = [("Stage", t.stage)]
        if a.get("area"):
            rows.append(("Area", a["area"]))
        speed = ""
        if a.get("frames"):
            done, total = a["frames"]
            rows.append(("Frames", f"{done:,} of {total:,}, {total - done:,} to go"))
        if a.get("engine"):
            rows.append(("Model", BACKENDS[a["engine"]].name))
        hardware = self.engine.hardware
        rows.append(("Device", hardware.get("gpu") or "Processor"))
        if t.overall > 0.01 and worked > 5 and a.get("frames") and a["frames"][0]:
            speed = self._speed(t, a["frames"][0], worked)
            if speed:
                rows.append(("Speed", speed))
        rows.append(("Time so far", span_text(max(0, worked))))
        soon = left is not None and left < 3
        rows.append(("Time left", "paused" if paused else "not known yet" if left is None else
                     "almost done" if soon else f"about {span_text(left)}"))
        if left is not None:
            rows.append(("Done at about", time.strftime("%H:%M", time.localtime(time.time() + left))))
        if a.get("size"):
            w, h = a["size"]
            scale = a.get("scale") or 1
            rows.append(("Working size", f"{w} × {h}" + (f", at {scale:.0%}" if scale < 1 else ", full resolution")))
        if a.get("memory"):
            m = a["memory"]
            rows.append(("Graphics memory", f"{size_text(m['own'])} here, {size_text(m['total'] - m['used'])} free of "
                                            f"{size_text(m['total'])}"))
        if t.note:
            rows.append(("Reused", t.note))
        states = {PAUSED: "Paused", STOPPING: "Stopping…"}
        return {"on": True, "stage": states.get(t.state, t.stage or "Preparing"), "overall": t.overall,
                "left": "" if left is None else "almost done" if soon else f"{span_text(left)} left",
                "title": t.title,
                "rows": [{"name": n, "value": v} for n, v in rows], "paused": paused,
                "stopping": t.state == STOPPING, "engine": a.get("engine", "")}

    @staticmethod
    def _speed(t: Task, frames: int, worked: float) -> str:
        """Frames of the present stage for each second, over the last half minute."""
        seen = t.__dict__.setdefault("_frames", [])
        stage = t.stage.split(" “")[0]
        if seen and (seen[-1][2] != stage or frames < seen[-1][1]):
            seen.clear()
        if not seen or frames > seen[-1][1]:
            seen.append((worked, frames, stage))
        while len(seen) > 2 and worked - seen[0][0] > 30:
            seen.pop(0)
        took = seen[-1][0] - seen[0][0]
        made = seen[-1][1] - seen[0][1]
        if took < 2 or not made:
            return ""
        rate = made / took
        return f"{rate:.1f} frames a second" if rate >= 1 else f"{1 / rate:.1f} seconds for each frame"

    def _about(self) -> dict:
        """What is finished, in numbers."""
        found = self.found
        if found.overall is None or not len(found.overall):
            return {"need": 0, "have": 0, "share": 0.0, "text": "Nothing to clean yet", "short": ""}
        need, have = int((found.overall > 0).sum()), int((found.overall == FULL).sum())
        text = "Nothing to clean yet" if not need else "All finished" if need == have else \
            f"{have:,} of {need:,} frames finished"
        if part := int((found.overall == PART).sum()):
            text += f", {part:,} partly"
        short = f"{100 * have // need}% finished" if need else ""
        if part and not have:
            short = f"{100 * part // need}% partly done"
        return {"need": need, "have": have, "share": have / need if need else 0.0, "text": text, "short": short}

    tasks = Property("QVariantList", _tasks, notify=queueChanged)
    waiting = Property(int, lambda s: len(s.queue.waiting()), notify=queueChanged)
    held = Property(str, lambda s: s.queue.held, notify=queueChanged)
    progress = Property("QVariantMap", _progress, notify=progressed)
    coverage = Property("QVariantMap", _about, notify=changed)
    numPreviews = Property(int, lambda s: len(s.previews), notify=changed)  # noqa: N815
    lengths = Property("QVariantList", lambda _s: list(LENGTHS), constant=True)
    managed = Property(bool, lambda _s: runtimes.managed(), constant=True)
