"""Previews, exports and what is finished. The queue does the work; this decides what goes in and what comes of it."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication

from .. import paths
from ..backends.registry import BACKENDS
from ..components import runtimes
from ..desk import previews, targets
from ..desk import report as reporting
from ..desk.forecast import Ask, Forecast
from ..desk.keep import Keep
from ..desk.loading import Loader
from ..desk.opening import QUEUE_FOLDER, VIDEO_FILTER, Opened, usable
from ..desk.queue import (
    AGAIN,
    DONE,
    FAILED,
    HELD,
    INTERRUPTED,
    KINDS,
    OVER,
    PAUSED,
    RUNNING,
    STOPPED,
    STOPPING,
    TROUBLE,
    WAITING,
    Queue,
    Task,
)
from ..desk.results import FULL, PART, Found, Results
from ..desk.words import clock
from ..media.writer import ENCODERS, KEEP, QUALITY_LABELS
from ..pipeline.export import estimate_size
from ..pipeline.integrity import kept_out_text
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


log = logging.getLogger(__name__)


class Work(QObject):
    changed = Signal()  # What is finished, or the previews.
    queueChanged = Signal()  # noqa: N815
    reportChanged = Signal()  # noqa: N815
    progressed = Signal()

    def __init__(self, studio, engine, folder: Path) -> None:
        super().__init__()
        self.s, self.engine, self.folder = studio, engine, folder
        self.queue = Queue(engine, folder, Keep(self._queue_folder()))
        self.forecast = Forecast()  # How much the waiting jobs are.
        self.forecast.changed.connect(self.progressed)
        self._ended = 0  # Jobs that ended, since each may change what is left for others.
        self._finding: Loader | None = None  # Compares a video that was moved.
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
        self._leading = False  # While the playhead is moved to where the render is.
        self._led = 0.0  # When it was moved last.
        self._step: tuple = ()  # The job, the area that is being made, since when, and the last frame of it.
        self.progressed.connect(self._moved)
        self.results.found.connect(self._found)
        self.results.damaged.connect(self._damaged)
        q = self.queue
        q.changed.connect(self._queue_changed)
        q.progressed.connect(self.progressed)
        q.finished.connect(self._finished)
        q.news.connect(self._news)
        q.stuck.connect(self._stuck)
        q.kept.connect(self._kept)
        self._was_kept = True
        QTimer.singleShot(0, self, self._welcome_back)

    # -- the queue on disk
    def _queue_folder(self) -> Path:
        """Where the list of jobs is kept: the usual place, or the folder the user chose instead. Makes nothing;
        if it cannot be made, saving says so, and the queue works without it."""
        self._queue_note = ""
        self._report: dict | None = None  # Of the job whose report is open.
        chosen = self.s.store.value("queue_folder", "")
        if chosen:
            if Path(chosen).is_dir():
                return Path(chosen)
            self._queue_note = (f"The folder you chose for the queue, {chosen}, is not there. The usual place is "
                                "used instead.")
        try:
            return paths.queue_dir()
        except OSError as exc:
            log.warning("The folder for the queue cannot be made", exc_info=True)
            self._queue_note = f"The folder for the queue cannot be made: {exc.strerror or exc}."
            return paths.queue_place()

    def _persist(self) -> dict:
        """Whether the queue is on disk, in words. ``text`` is empty when there is nothing to tell."""
        p = {**self.queue.persistence(), **self.queue.unkept()}
        jobs = len(p["jobs"])  # Those that closing now would lose.
        many = f"{jobs} job{'s' * (jobs != 1)}"
        text = short = ""
        if p["at_risk"]:
            short = "Queue not saved"
            if p["state"] == "never":
                text = (f"The queue cannot be saved at all, so {many} would be lost if CleanFrame closed. Work goes "
                        f"on as usual. {p['why']}.")
            elif p["state"] == "copies":
                text = (f"The list of jobs is saved, but {self.unkept(p)} That is needed to go on after a restart, "
                        f"so {many} would be lost if CleanFrame closed. Work goes on as usual, and saving is tried "
                        f"again every few seconds. {p['why']}.")
            else:
                text = (f"The latest changes to the queue are not saved, so they would be lost if CleanFrame closed "
                        f"({many}). What was saved before is still there. {p['why']}.")
            if p["accepted"]:
                text = f"The queue is not saved, as you chose ({many}). {p['why']}."
        return {**p, "text": text, "short": short, "jobs": jobs, "usual": not self.s.store.value("queue_folder", "")}

    @staticmethod
    def unkept(p: dict) -> str:
        """Which jobs have no copy of their project with the list, in a sentence. Empty if all have."""
        titles = [f"“{c['title']}”" for c in p["copies"]]
        if not titles:
            return ""
        more = f" and {len(titles) - 3} more" if len(titles) > 3 else ""
        return (f"the copy of the project of {', '.join(titles[:3])}{more} could not be kept with it."
                if len(titles) > 1 else f"the copy of the project of {titles[0]} could not be kept with it.")

    def _kept(self) -> None:
        p = self.queue.persistence()
        fine = p["state"] == "saved"
        if fine and not self._was_kept:
            self.s.say("The queue is saved again.", kind="done")
        elif not fine and self._was_kept and p["at_risk"]:
            self.s.say(self._persist()["text"], action="queue", button="Show", kind="warn", stay=True, app=True)
        self._was_kept = fine or not p["at_risk"]
        self.queueChanged.emit()

    def save_queue(self) -> None:
        """Try again now."""
        if self.queue.save() and self.queue.persistence()["state"] == "saved":
            self.s.say("The queue is saved.", kind="done")
        else:
            self.s.say(f"The queue still cannot be saved. {self.queue.persistence()['why']}.", action="queue.elsewhere",
                       button="Keep it elsewhere…", kind="warn", stay=True)
        self.queueChanged.emit()

    def keep_queue_elsewhere(self, usual: bool = False) -> None:
        """Choose another folder for the list of jobs, for this window and those that are started later."""
        if usual:
            folder = paths.queue_place()
        else:
            start = str(Path.home()) if self.queue.persistence()["state"] != "saved" else str(self.queue.keep.folder)
            folder = self.s.dialogs.pick_folder("Folder for the queue", start)
            if not folder:
                return
            folder = Path(folder) / QUEUE_FOLDER
        if self.queue.keep and Path(folder) == self.queue.keep.folder:
            return self.save_queue()
        why = self.queue.keep_in(Path(folder))
        if why:
            return self.s.say(f"The queue cannot be kept there. {why}.", action="queue.elsewhere",
                              button="Choose another…", kind="error", stay=True)
        self.s.store.setValue("queue_folder", "" if usual else str(folder))
        self.s.say(f"The queue is kept in {folder} from now on.", kind="done")
        self.queueChanged.emit()

    def may_close(self) -> bool:
        """Before the window closes: is the queue on disk? If not and jobs would be lost, the user decides."""
        q = self.queue
        self.closing_saved = False  # Whether the user is left believing that the queue is on disk.
        while not q.save_for_closing():
            p = self._persist()
            if not p["at_risk"]:
                break
            copies = [self.unkept(p)] if p["list"] == "saved" else []
            choice = self.s.dialogs.queue_unsaved(p["jobs"], p["why"], *copies)
            if choice == "elsewhere":
                self.keep_queue_elsewhere()  # And then once more from the top: it may be saved now.
                continue
            if choice == "back":
                q.save()  # As an open window's list again, if it works now.
                return False
            if choice == "close":
                log.warning("Closing without the queue on disk, as the user chose: %d jobs", p["jobs"])
                break
        else:
            self.closing_saved = True
        return True

    def _welcome_back(self) -> None:
        """What was left from the last time. Nothing starts by itself."""
        for note in (self._queue_note, *self.queue.notes):
            if note:
                self.s.say(note, kind="warn", stay=True, app=True)
        if self._persist()["text"]:  # What was found could not be written into this window's own list.
            self._was_kept = True
            self._kept()
        left = self.queue.restored()
        broken = sum(t.state == INTERRUPTED for t in left)
        if left:
            what = f"{len(left)} job{' waits' if len(left) == 1 else 's wait'} in the queue from the last time"
            self.s.say(what + (", and one of them was interrupted." if broken == 1 and len(left) > 1 else
                               ". It was interrupted." if broken else "."), action="queue.continue",
                       button="Go on", stay=True)

    def open(self, project) -> None:
        self.found, self.trouble, self.report, self.last_export = Found(), {}, "", ""
        self.previews = [tuple(r) for r in project.previews if r[1] <= len(self.s.index)] if project else []
        self.preview = self.previews[-1] if self.previews else None
        self.exports = project.export if project else None
        self.results.bad.clear()
        self.changed.emit()

    def close(self) -> None:
        self._clock.stop()
        self.forecast.close()
        if self._finding:
            self._finding.wait(16000)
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
        self._lead()
        self._steps()
        if (now := self.render()) != self._shown:
            self._shown = now
            line.canvas_changed.emit()

    def _lead(self) -> None:
        """Move the playhead to where the render is, if the user wants to watch."""
        s, at, now = self.s, self.render_at(), time.monotonic()
        if at < 0 or not s.prefs.get("follow_render") or s.play.playing or s.edit.stroking or s.line.drag or \
                now - self._led < 1 or at == s.play.position:
            return
        self._led, self._leading = now, True
        try:
            s.play.seek(at)
        finally:
            self._leading = False

    def stop_following(self) -> None:
        """Whoever goes elsewhere is not pulled back."""
        if not self._leading and self.s.prefs.get("follow_render") and self.render_at() >= 0:
            self.s.prefs.set("follow_render", False)
            self.s.say("The playhead does not follow the render any more.", action="follow.render", button="Follow")

    def _steps(self) -> None:
        """Say when the next area begins, because the place of the render goes back to its start then."""
        t = next(iter(self._mine(RUNNING)), None)
        about = t.about if t else {}
        if not about.get("step"):
            return
        now, was = time.monotonic(), self._step
        if was and was[0] == t.id and was[1] != about["area"]:
            if now - was[2] > 15:  # Short ones would only flicker.
                back = f" It begins at {clock(self.s.index.time(about['at']))}." if about["at"] < was[3] else ""
                self.s.say(f"{was[1]} is complete. Starting {about['area']}.{back}", kind="done")
            was = ()
        since = was[2] if was and was[0] == t.id else now
        self._step = t.id, about["area"], since, about["at"]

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
    def start(self, what: str, one: bool = False, force: bool = False,
              span: tuple[int, int] | None = None) -> None:
        """``clip`` around the playhead, ``frame``, ``loop`` range, ``part`` that is exported, ``area`` for its whole
        time, ``previews`` that exist already, ``rest`` of the video, or the ``span``. ``one`` means
        only the selected area."""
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
        elif what == "span":
            ranges = [span]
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
        task.project_file = str(self.s.project_path or "")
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
               replace: bool = False, recover: bool = False) -> None:
        """``span``: only these frames. ``replace``: the user agreed to replace a file that is there. ``recover``:
        frames that cannot be read may be left out, which is told afterwards."""
        self.exports, self.s.dirty = settings, True
        project = self.s.project()
        t = self.s.index.time
        only = f", {clock(t(span[0]))} – {clock(t(span[1]))}" if span else ""
        self.queue.tasks = [t for t in self.queue.tasks if not (t.state == DONE and t.target == target)]
        a, b = span or (0, len(self.s.index))
        need = estimate_size(self.s.info, b - a, settings.encoder if settings.encoder == KEEP else settings.quality,
                             (b - a) / len(self.s.index))
        self._add(Task("export", f"Export “{Path(target).name}”{only}", project.id, Path(self.s.info.path).name,
                       ranges=[span or (0, len(self.s.index))], target=target, clean=clean, replace=replace,
                       recover=recover,
                       need=need, codec=self.s.info.codec))

    def targets(self) -> list[str]:
        """Where exports that are not done yet will be saved."""
        return sorted(self.queue.targets())

    # -- the queue from the last time, and jobs that cannot start
    def _stuck(self, task: Task) -> None:
        self.s.say(f"{task.title} cannot start. {task.trouble}", action="queue", button="Show", kind="warn", stay=True)

    def locate(self, task: Task) -> None:
        """Find the video of a job again, and make sure that it is the same one."""
        if self._finding:
            return self.s.say("Another video is still being compared.")
        path = task.source["path"]
        if not Path(path).is_file():
            path = self.s.dialogs.pick(f"Find {Path(path).name}", str(Path(path).parent), VIDEO_FILTER)
        if not path or not task.file:
            return None
        self.s.say(f"Comparing “{Path(path).name}” with the video of this job…")
        self._finding = loader = Loader(str(task.file), path)

        def end(then) -> None:
            loader.wait()
            self._finding = None
            then()

        def same(got: Opened) -> None:
            n = self.queue.relink(got.info.identity())
            self.s.say(f"It is the same video, so {'the job' if n < 2 else f'{n} jobs'} can go on.", kind="done")

        loader.loaded.connect(lambda got: end(lambda: same(got)))
        loader.failed.connect(lambda text: end(lambda: self.s.problem("This is another video", text)))
        loader.missing.connect(lambda was: end(lambda: self.s.problem("Not found", f"The video is not at {was}.")))
        loader.start()
        return None

    def redirect(self, task: Task) -> None:
        """Choose another place for an export."""
        old = Path(task.target)
        name = self.s.dialogs.pick("Save the export as", str(targets.free(old, self.queue.targets(task))),
                                   f"Video (*{old.suffix})", save=True)
        if not name:
            return
        new = Path(name).with_suffix(old.suffix)
        if targets.same_file(new, task.source.get("path", "")):
            return self.s.problem("Choose another name", "That would replace the original video.")
        if targets.key(new) in self.queue.targets(task):
            return self.s.problem("Choose another name", f"Another export in the queue will be saved as “{new.name}”.")
        # The system's dialog asks before a file is replaced, about the name that was typed. Only that answer is
        # leave to replace: the name with the video's ending put on it may be another one ("clip.mov" becomes
        # "clip.mp4"), which nobody was asked about. A file that is there under it stays; the video gets a number.
        asked = targets.key(new) == targets.key(Path(name))
        self.queue.redirect(task, str(new), asked and new.exists())

    def open_of(self, task: Task) -> None:
        """Open the project that a job was made from, as recent as possible."""
        rescue = paths.sessions_dir() / f"{task.project_id}.cleanframe"
        file = next((f for f in (Path(task.project_file or "-"), rescue, task.file) if f and f.is_file()), None)
        if file is None:
            return self.s.say("Its project is not there any more.")
        if self.s.may_discard():
            self.s.open(str(file))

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
        self.s.batch_.queue_changed(task)
        self._ended += 1
        self.s.cuts.look_again()
        self.results.bad.clear()  # The job repaired damaged files, and a repaired one can have the same name.
        mine = task.project_id == self.s.project_id and self.s.info is not None
        if mine:
            self.trouble = {a: [r] for a, r in task.busy.items()} if task.state == FAILED else {}
        if task.state == DONE and task.kind == "export":
            self.last_export = task.reply["path"]
            partly = previews.qualified(task.reply)
            how = partly.removeprefix("Saved")  # ", with warnings", "; not everything could be checked", …
            self.s.say(f"Saved “{Path(task.reply['path']).name}”{', ' + how.strip() if how[:1] == ' ' else how}. "
                       f"{previews.exported(task.reply, clock)}", action="export.reveal", button="Show in folder",
                       kind="warn" if partly else "done", stay=True)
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
                    self.s.say("The whole video is clean, but there is no video file yet. Export it to get one.",
                               action="export", button="Export", kind="done", stay=True)
                else:
                    self._show(task.ranges)
            loops = task.kind != "rest" and self.s.prefs.get("loop") == "preview" and self.s.prefs.get("autoplay")
            self.report = previews.report(task.reply, task.kind == "frame", loops)
        elif task.state == DONE:
            self.s.say(f"Finished for “{task.video}”: {task.title}", kind="done")
        elif task.state == FAILED and task.details.get("recoverable"):
            self.s.say(f"{task.title} did not work, and nothing was saved. {task.error} {task.hint}".strip(),
                       action=f"queue.recover {task.id}", button="Export what can be read", kind="error", stay=True)
        elif task.state == FAILED:
            self.s.say(f"{task.title} did not work. {task.error} {task.hint}".strip(), action=f"queue.retry {task.id}",
                       button="Try again", kind="error", stay=True)
        elif task.state in (STOPPED, INTERRUPTED):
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
        self._forecast()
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
                task = q.find(key)
                kept = Path(task.finished.get("file") or "-") if task and task.state == FAILED else None
                q.remove(key)
                if kept and kept.is_file() and q.find(key) is None:
                    # Its video was finished and had no name yet. Taking the job off the list deletes nothing.
                    self.s.say(f"The finished video of that job is still in its folder, as “{kept.name}”.")
            case "up" | "down":
                q.move(key, -1 if what == "up" else 1)
            case "save":
                self.save_queue()
            case "report" if task:
                self.show_report(task)
            case "elsewhere":
                self.keep_queue_elsewhere()
            case "unkept":
                q.accept_unsaved()
            case "retry" | "recover":
                self.trouble = {}
                if q.held:
                    self.engine.start()
                q.retry(key) if what == "retry" else q.recover(key)
            case "refresh" if task:
                q.refresh(task, self.s.project())
            case "renew" if task:
                if (new := q.renew(task, self.s.project())) and new is not task:
                    self.s.say(f"Added to the queue: {new.title}")
            case "resume all":
                if q.held:
                    self.engine.start()
                q.resume_all()
            case "hold" | "unhold":
                q.hold(key, what == "hold")
            case "locate" if task:
                self.locate(task)
            case "redirect" if task:
                self.redirect(task)
            case "open" if task:
                self.open_of(task)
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
            again = t.state in AGAIN and (not t.lost or bool(t.finished.get("file")))
            out.append({"id": t.id, "kind": t.kind, "title": t.title, "state": t.state, "mine": mine,
                        "unsaved": t.loose if t.state != DONE and not t.lost else "",
                        # A finished video that only waits for a name: it can be saved here or elsewhere.
                        "kept": t.state == FAILED and bool(t.finished.get("file")),
                        "hold": t.hold, "trouble": t.trouble, "fault": t.fault, "again": again,
                        "recoverable": t.state == FAILED and bool(t.details.get("recoverable")),
                        # What the export's own record says of it, in a few words: empty if every check passed.
                        "qualified": (partly := previews.qualified(t.reply) if t.state == DONE else ""),
                        "partly": bool(partly),
                        "warning": " ".join(t.reply.get("notes", ())) if partly else "",
                        "target": t.target, "how": self._how(t), "when": self._when(t.updated if t.state in OVER else
                                                                                    t.created),
                        "openable": not mine and t.state != DONE,
                        "video": "" if mine else t.video, "areas": ", ".join(t.names),
                        "engines": ", ".join(BACKENDS[e].name for e in t.engines), "outdated": t.outdated,
                        "error": f"{t.error} {t.hint}".strip(),
                        "took": span_text(t.worked()) if t.state in OVER and t.worked() >= 1 else "",
                        "reused": self._reused(t), "over": t.state in OVER, "note": t.note,
                        # Not for a video that is finished: it was made from the areas as they were.
                        "refreshable": bool(t.outdated and (t.state == WAITING or again) and mine
                                            and not t.finished.get("file"))})
        return out

    @staticmethod
    def _how(t: Task) -> str:
        """An export's settings in a few words."""
        if not t.settings:
            return ""
        e = t.settings.get("encoder")
        if e == KEEP:
            return "pictures copied"
        name = next((x.label.split(" (")[0] for x in ENCODERS if x.id == e), "codec of the video")
        return f"{name}, {QUALITY_LABELS.get(t.settings.get('quality'), '').lower()}"

    @staticmethod
    def _when(at: float) -> str:
        then = time.localtime(at)
        today = time.localtime()[:3] == then[:3]
        return time.strftime("%H:%M" if today else "%Y-%m-%d %H:%M", then)

    def _counts(self) -> dict:
        """The queue as a whole."""
        q, restored = self.queue, self.queue.restored()
        waits = q.waiting()
        return {"waiting": len(waits), "ready": sum(not t.hold for t in waits), "restored": len(restored),
                "interrupted": sum(t.state == INTERRUPTED for t in restored),
                "held": sum(t.hold == HELD for t in waits), "trouble": sum(t.hold == TROUBLE for t in waits),
                "done": sum(t.state == DONE for t in q.tasks), "failed": sum(t.state == FAILED for t in q.tasks)}

    @staticmethod
    def _reused(t: Task) -> str:
        s = t.reply.get("summary") if t.state == DONE else None
        if not s:
            return ""
        return f"{s['frames_rendered']:,} frames made, {s['frames_reused']:,} reused"

    def _progress(self) -> dict:
        t = self.queue.running()
        if t is None:
            return {"on": False, "stage": "", "overall": 0.0, "left": "", "rows": [], "more": [], "title": "",
                    "paused": False, "stopping": False, "engine": "",
                    "behind": "", "order": ""}
        a, now, paused = t.about, time.monotonic(), t.state == PAUSED
        worked = t.worked(now) - ((now - self.queue._paused_at) if paused else 0)
        left = None if paused else self._left(t, worked)
        rows, more = [("Stage", t.stage)], []
        if a.get("area"):
            k, n = a.get("step") or (1, 1)
            rows.append(("Area", a["area"] + (f"   ·   {k} of {n} to make" if n > 1 else "")))
        speed = ""
        if a.get("frames"):
            done, total = a["frames"]
            rows.append(("Frames", f"{done:,} of {total:,}, {total - done:,} to go"))
        if t.overall > 0.01 and worked > 5 and a.get("frames") and a["frames"][0]:
            speed = self._speed(t, a["frames"][0], worked)
            if speed:
                more.append(("Speed", speed))
        soon = left is not None and left < 3
        rows.append(("Time left", "paused" if paused else "not known yet" if left is None else
                     "almost done" if soon else f"about {span_text(left)}"))
        if left is not None:
            at = time.localtime(time.time() + left)
            rows.append(("Done at about", time.strftime("%H:%M" if left < 72000 else "%A, %H:%M", at)))
            if a.get("own") and a["own"] < 0.97 and left > 60:  # Something else follows this area.
                rows.append(("Left for this area", f"about {span_text(left * a['own'])}"))
        rows.append(("Time so far", span_text(max(0, worked))))
        if a.get("engine"):
            more.insert(0, ("Model", BACKENDS[a["engine"]].name))
        more.insert(1 if a.get("engine") else 0, ("Device", self.engine.hardware.get("gpu") or "Processor"))
        if a.get("size"):
            w, h = a["size"]
            scale = a.get("scale") or 1
            seen = [max(64, round(n * scale / 8) * 8) for n in (w, h)]
            more.append(("The model sees", f"{w} × {h}, full resolution" if scale >= 0.999 else
                         f"{seen[0]} × {seen[1]}, {scale:.0%} of {w} × {h}"))
        if a.get("window"):
            more.append(("At a time", f"{a['window']} frames"))
        if a.get("blending") is not None:
            more.append(("Blending", self._each(a["blending"])))
        if a.get("encoding") is not None:
            more.append(("Encoding", self._each(a["encoding"])))
        if a.get("memory"):
            m = a["memory"]
            more.append(("Graphics memory", f"{size_text(m['own'])} here, {size_text(m['total'] - m['used'])} free of "
                                            f"{size_text(m['total'])}"))
        if a.get("ram"):
            more.append(("Memory", f"{size_text(a['ram'])} for the engine"))
        if a.get("reused") and a["reused"][0]:
            more.append(("Used again", f"{a['reused'][0]:,} of {a['reused'][1]:,} area frames were finished before"))
        if t.note:
            more.append(("Plan", t.note))
        states = {PAUSED: "Paused", STOPPING: "Stopping…"}
        return {"on": True, "stage": states.get(t.state, t.stage or "Preparing"), "overall": t.overall,
                "left": "" if left is None else "almost done" if soon else f"{span_text(left)} left",
                "title": t.title,
                "rows": [{"name": n, "value": v} for n, v in rows],
                "more": [{"name": n, "value": v} for n, v in more], "paused": paused,
                "order": self._order(a), "stopping": t.state == STOPPING, "engine": a.get("engine", ""),
                "behind": self._behind(left)}

    @staticmethod
    def _order(a: dict) -> str:
        """Why the place of the render goes back."""
        k, n = a.get("step") or (1, 1)
        if n < 2:
            return ""
        return ("One after the other: each goes through its time from the beginning, so the marker of the render goes "
                f"back {'once more' if n - k == 1 else f'{n - k} more times'}." if k < n else
                "This is the last one. The others are finished.")

    @staticmethod
    def _left(t: Task, worked: float) -> float | None:
        """Seconds, from the speed of this job. Before that is known, from how long the like took before."""
        if (left := t.pace.left(worked)) is not None:
            return left
        said = t.about.get("expected")
        if said is None:
            return None
        since = t.__dict__.setdefault("_said", (said, worked))
        if since[0] != said:
            t.__dict__["_said"] = since = said, worked
        return max(0.0, said - (worked - since[1]))

    @staticmethod
    def _each(seconds: float) -> str:
        return f"{1000 * seconds:,.1f} ms for each frame"

    def _behind(self, left: float | None) -> str:
        """What comes after the running job."""
        after = self.queue.ready()
        if not after:
            return ""
        loads = [self.forecast.of(t.id) for t in after]
        text = f"{len(after)} more job{'' if len(after) == 1 else 's'}"
        known = [x.seconds for x in loads if x and x.seconds is not None]
        if left is not None and len(known) == len(after) and left + sum(known) >= 60:
            text += f", about {span_text(left + sum(known))} for all"
        return text

    def _overall(self) -> dict:
        """The queue as a whole, while it works: how many jobs, and how much is left to make."""
        q, now = self.queue, self.queue.running()
        after, done = q.ready(), [t for t in q.round if t.state == DONE]
        if now is None or len(after) + len(q.round) == 0:
            return {"on": False, "text": "", "work": "", "share": 0.0}
        n = len(q.round) + 1 + len(after)
        loads = [self.forecast.of(t.id) for t in after]
        rest = 0
        if now.about.get("frames") and now.about.get("layer"):
            rest = now.about["frames"][1] - now.about["frames"][0]
        rest += sum(x.frames for x in loads if x)
        ready = sum(x.ready for x in loads if x)
        failed = sum(t.state == FAILED for t in q.round)
        work = f"{rest:,} area frames to make" if rest else "Nothing left to repair, only files to write"
        if None in loads:
            work = "Working out how much is left…"
        elif ready:
            work += f", {ready:,} finished already"
        return {"on": True, "text": f"Job {len(q.round) + 1} of {n}   ·   {len(done)} done" +
                (f", {failed} failed" if failed else "") + f", {len(after)} to come", "work": work,
                "share": (len(q.round) + now.overall) / n}

    def _forecast(self) -> None:
        asks = [Ask(t.id, (t.updated, self._ended), t.file, t.kind, tuple(t.ranges),
                    None if t.areas is None else tuple(t.areas), t.force, t.clean, t.codec)
                for t in self.queue.ready() if t.file]
        self.forecast.want(asks, self.engine.hardware.get("devices", ("cpu",)) if self.engine else ("cpu",))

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
            return {"need": 0, "have": 0, "share": 0.0, "text": "Nothing to clean yet", "short": "", "stood": "",
                    "kept_out": ""}
        need, have = int((found.overall > 0).sum()), int((found.overall == FULL).sum())
        text = "Nothing to clean yet" if not need else "All finished" if need == have else \
            f"{have:,} of {need:,} frames finished"
        if part := int((found.overall == PART).sum()):
            text += f", {part:,} partly"
        short = f"{100 * have // need}% finished" if need else ""
        if part and not have:
            short = f"{100 * part // need}% partly done"
        return {"need": need, "have": have, "share": have / need if need else 0.0, "text": text, "short": short,
                "stood": previews.stood(found.stood_in), "kept_out": kept_out_text(found.kept_out)}

    def again_stood(self) -> None:
        """Reconstruct again only the runs for which another frame stood in for one that could not be read.
        Everything else stays as it is."""
        stood = self.found.stood_in
        if not stood:
            return self.s.say("No result here was made with a stand-in frame.")
        ranges = sorted({tuple(e["window"]) for e in stood})
        merged = [list(ranges[0])]
        for a, b in ranges[1:]:
            if a <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        n = len({(e["area_id"], e["requested"]) for e in stood})
        self._add(Task("again", f"Reconstruct again where {n} frame{'s' * (n != 1)} could not be read",
                       self.s.project_id, Path(self.s.info.path).name, areas=sorted({e["area_id"] for e in stood}),
                       ranges=[tuple(r) for r in merged], force=True, only=[list(r) for r in ranges]))

    # -- the report of a job
    def show_report(self, task: Task) -> None:
        self._report = reporting.make(task)
        self.reportChanged.emit()
        self.s.reportWanted.emit()

    def report_last(self) -> None:
        """Of the job that ended last."""
        over = [t for t in self.queue.tasks if t.state in OVER]
        if over:
            self.show_report(max(over, key=lambda t: t.updated))

    def _shown_report(self) -> dict:
        r = self._report
        if not r:
            return {}
        row = lambda c: {**c, "label": reporting.LABEL[c["state"]]}  # noqa: E731
        return {"state": r["state"], "label": reporting.LABEL[r["state"]],
                "title": f"{reporting.KIND.get(r['job']['kind'], '')}: {r['job']['title']}",
                "lines": reporting.brief(r), "problems": [row(c) for c in reporting.problems(r)],
                "checks": [row(c) for c in r["checks"]], "text": reporting.text(r)}

    @Slot()
    def closeReport(self) -> None:  # noqa: N802
        self._report = None

    @Slot()
    def copyReport(self) -> None:  # noqa: N802
        if self._report:
            QGuiApplication.clipboard().setText(reporting.text(self._report))
            self.s.say("The report is on the clipboard.", kind="done")

    @Slot(str)
    def saveReport(self, kind: str) -> None:  # noqa: N802
        """As text for reading or as JSON for programs, where the user says. Nothing is sent anywhere."""
        r = self._report
        if not r:
            return
        safe = "".join(c if c.isalnum() or c in " -_()." else "_" for c in r["job"]["title"])[:60].strip() or "job"
        stamp = time.strftime("%Y-%m-%d %H%M", time.localtime(r["job"]["ended"] or r["written_at"]))
        start = Path(self.s.store.value("report_folder", "") or self.s.store.value("folder", "") or Path.home())
        name = self.s.dialogs.pick("Save the report", str(start / f"CleanFrame report {safe} {stamp}.{kind}"),
                                   "Structured data (*.json)" if kind == "json" else "Text (*.txt)", save=True)
        if not name:
            return
        try:
            # A saved report has everything, also the lists that are too long for the window.
            Path(name).write_text(reporting.as_json(r) if kind == "json" else reporting.text(r, True) + "\n", "utf-8")
        except OSError as exc:
            self.s.say(f"The report could not be saved: {exc.strerror or exc}.", kind="error", stay=True)
            return
        self.s.store.setValue("report_folder", str(Path(name).parent))
        self.s.say(f"Saved {Path(name).name}", kind="done")

    jobReport = Property("QVariantMap", _shown_report, notify=reportChanged)  # noqa: N815
    tasks = Property("QVariantList", _tasks, notify=queueChanged)
    waiting = Property(int, lambda s: len(s.queue.waiting()), notify=queueChanged)
    counts = Property("QVariantMap", _counts, notify=queueChanged)
    held = Property(str, lambda s: s.queue.held, notify=queueChanged)
    persist = Property("QVariantMap", _persist, notify=queueChanged)
    progress = Property("QVariantMap", _progress, notify=progressed)
    overall = Property("QVariantMap", _overall, notify=progressed)
    coverage = Property("QVariantMap", _about, notify=changed)
    numPreviews = Property(int, lambda s: len(s.previews), notify=changed)  # noqa: N815
    lengths = Property("QVariantList", lambda _s: list(LENGTHS), constant=True)
    managed = Property(bool, lambda _s: runtimes.managed(), constant=True)
