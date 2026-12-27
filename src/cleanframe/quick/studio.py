"""The open project and everything around it. QML knows this object as ``studio``."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import tempfile
import uuid
from itertools import count
from pathlib import Path

import cv2
from PySide6.QtCore import Property, QObject, QSettings, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication

from .. import __version__, about, guard, paths, updates
from ..backends.registry import BACKENDS
from ..components import runtimes
from ..desk import opening, previews, targets
from ..desk.engine import Engine
from ..desk.loading import Loader
from ..desk.opening import Opened
from ..desk.session import Session, recoverable
from ..desk.words import clock
from ..media import FrameIndex, MediaInfo, planar_format
from ..project import ExportSettings, ProcessSettings, Project
from .attention import Attention
from .batch import Batch
from .commands import Commands
from .cuts import Cuts
from .dialogs import Dialogs
from .editor import Editor
from .film import Film, Reading
from .hearing import Hearing
from .playback import Playback
from .player import Player, Shown
from .prefs import DEFAULTS, Prefs
from .recent import Recent
from .spot import Spot
from .theme import ICONS, TOKENS
from .timeline import Timeline
from .tools import OUTLINES, ROUND, TOOLS, Tools
from .view import View
from .waves import Waves
from .work import Work, size_text

log = logging.getLogger(__name__)
LAYOUTS = {  # What each workspace shows and how large.
    "standard": {"show_tools": True, "show_inspector": True, "show_timeline": True, "timeline_height": 208.0,
                 "inspector_width": 316.0},
    "precision": {"show_tools": True, "show_inspector": True, "show_timeline": True, "timeline_height": 132.0,
                  "inspector_width": 316.0},
    "timeline": {"show_tools": True, "show_inspector": True, "show_timeline": True, "timeline_height": 360.0,
                 "inspector_width": 290.0},
    "review": {"show_tools": False, "show_inspector": False, "show_timeline": True, "timeline_height": 150.0,
               "inspector_width": 316.0},
    "minimal": {"show_tools": True, "show_inspector": False, "show_timeline": True, "timeline_height": 96.0,
                "inspector_width": 316.0}}
OPENED = {"precision": {"mask": True, "advanced": True, "time": False, "info": False},
          "standard": {"mask": True, "advanced": False, "time": True, "info": False}}
SOON = 7000  # Milliseconds until a message goes by itself.


class Studio(QObject):
    opened = Signal()  # Another video, or none.
    told = Signal()  # Something small changed: saved or not, hardware, what is missing.
    pictureChanged = Signal()  # noqa: N815
    noticesChanged = Signal()  # noqa: N815
    guideChanged = Signal()  # noqa: N815
    closing = Signal()
    # Things that only QML can show.
    markerWanted = Signal(str)  # noqa: N815
    batchWanted = Signal()
    reportWanted = Signal()  # noqa: N815
    renameWanted = Signal(int)  # noqa: N815
    queueWanted = Signal()  # noqa: N815
    timeWanted = Signal()  # noqa: N815
    searchWanted = Signal()  # noqa: N815
    settingsWanted = Signal()  # noqa: N815
    shortcutsWanted = Signal()  # noqa: N815
    infoWanted = Signal()  # noqa: N815
    fullscreenWanted = Signal()  # noqa: N815
    quietWanted = Signal()  # noqa: N815
    escaped = Signal()

    def __init__(self, ai: bool = True) -> None:
        super().__init__()
        self.store = QSettings(str(paths.home() / "settings.ini"), QSettings.Format.IniFormat)
        self._temp = tempfile.TemporaryDirectory(prefix="cleanframe-", ignore_cleanup_errors=True)
        self.info: MediaInfo | None = None
        self.index: FrameIndex | None = None
        self.shown: Shown | None = None
        self._undrawn = False  # Whether ``shown`` still has to reach the screen.
        self.loop: tuple[int, int] | None = None
        self.part: tuple[int, int] | None = None  # What an export contains, if not the whole video.
        self.session: Session | None = None
        self.project_id, self.project_path = "", None
        self._opened_format, self._extra, self._dirty = 0, {}, False
        self.limits = {"device": "auto", "vram_limit_gb": 0.0, "ram_limit_gb": 0.0, "strict_input": False,
                       "stand_in_limit": 5}
        self.encoders: list[str] | None = None
        self.releases: list | None = None
        self.new_version = ""
        self._rescue: bool | None = None  # Is there unsaved work to recover? Looked up when it is asked for.
        self._loader: Loader | None = None
        self._reading: Reading | None = None
        self._ready: dict[str, bool] = {}
        self._notices: list[dict] = []
        self._numbers = count(1)
        self._hardware = ("Looking for a graphics card…", "", "busy")
        self._guide: dict = {}
        self._update_check = None
        self._closed = False
        self.restart: list[str] | None = None  # What to start once this window is gone.

        self.engine = Engine() if ai else None
        self.prefs = Prefs(self.store)
        self.recent = Recent(self.prefs)
        self.player, self.film, self.waves = Player(), Film(), Waves()
        self.waves.on = self.prefs.get("wave")
        self.view = View()
        self.play = Playback(self)
        self.hearing = Hearing(self)
        self.work = Work(self, self.engine, Path(self._temp.name))
        self.edit = Editor(self)
        self.tools = Tools(self)
        self.cuts = Cuts(self)
        self.line = Timeline(self)
        self.cuts.made.connect(self.line.canvas_changed)
        self.spot_ = Spot(self)
        self.dialogs = Dialogs(self)
        self.batch_ = Batch(self)
        self.attention = Attention(self)
        self.commands = Commands(self)

        self._keep = QTimer(self, singleShot=True, interval=700, timeout=self.work.check)  # The recovery copy.
        self._guiding = QTimer(self, singleShot=True, interval=30, timeout=self._look_around)
        for signal in (self.told, self.play.moved, self.play.stateChanged, self.tools.changed, self.edit.changed,
                       self.edit.maskChanged, self.view.looked, self.work.changed, self.pictureChanged):
            signal.connect(self._guide_soon)
        if self.engine:
            self.engine.ready.connect(self._engine_ready)
            self.engine.broken.connect(self._engine_broken)
        self.player.shown.connect(self._show)
        self.player.failed.connect(lambda text: self.problem("Playback problem", text))
        self.player.stopped.connect(self.play.ended)
        self.play.moved.connect(self._moved)
        self.view.looked.connect(self.edit.follow)
        self.play.stateChanged.connect(self._play_state)
        self.prefs.changed.connect(self._pref_changed)
        p = self.prefs
        self.view.set_lens(None, p.get("lens_zoom"), p.get("lens_docked"), p.get("lens_grid"))

    # -- starting and ending
    def started(self, file: str = "") -> None:
        """The window is on screen."""
        from ..ui import setup

        if setup.wanted(self.store):
            QTimer.singleShot(0, self.dialogs.setup)
        elif file:
            self.open(file)
        elif any(r.crashed for r in recoverable()):
            self.say("CleanFrame did not close normally last time. Your work can be recovered.", action="recover",
                     button="Recover", kind="warn", stay=True)
        elif self.prefs.get("reopen") and (last := next(iter(sorted(
                self.recent.items, key=lambda i: -i.get("when", 0))), None)) and Path(last["path"]).is_file():
            self.open(last["path"])
        if self.store.value("updates/auto", False, type=bool) and updates.due():
            QTimer.singleShot(8000, self, self._look_for_updates)  # Starting up comes first.

    def introduce(self) -> None:
        """Once, to somebody who knows the classic window and gets this one after an update."""
        self.say("This is CleanFrame's new window. Your projects, finished results and AI models are all here. The "
                 "classic window stays available in the CleanFrame menu.", action="classic", button="Classic window…",
                 stay=True)

    def _look_for_updates(self) -> None:
        """Quietly: a failure is not worth a message."""
        from ..ui.updates import Check, use_betas

        def found(releases: list) -> None:
            self.releases = releases
            if new := updates.newer(releases, betas=use_betas(self.store)):
                self.new_version = str(new.version)
                self.say(f"CleanFrame {new.version} is available.", action="updates", button="Look")

        self._update_check = Check()
        self._update_check.found.connect(found)
        self._update_check.start()

    @Slot(result=bool)
    def mayClose(self) -> bool:  # noqa: N802
        """Ask about running and unsaved work. Then everything is put away."""
        if self._closed:
            return True
        q = self.work.queue
        if q.running():
            more = f" {len(q.waiting())} more wait in the queue." if q.waiting() else ""
            if not self.dialogs.ask("Stop and close?", f"CleanFrame is still working.{more}", "Stop and close",
                                    "Keep working", detail="Finished work and the queue are kept, so you can go on "
                                    "the next time. Nothing starts by itself then."):
                self.restart = None
                return False
        if not self.may_discard() or not self.work.may_close():
            self.restart = None
            return False
        self.close()
        return True

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._remember()
        self.closing.emit()
        for timer in (self._keep, self._guiding, self.line._film, self.edit._count, self.commands._soon):
            timer.stop()
        self.attention.close()
        at_risk = sum(t.state not in ("done", "failed", "stopped") for t in self.work.queue.tasks)
        keep = self.work.queue.keep
        if not self.work.queue.close() and getattr(self.work, "closing_saved", False) and at_risk:
            # It was on disk a moment ago, when closing was agreed to, and the last save did not work (the drive
            # went away in between). Closing cannot be taken back here; that it happened is not kept quiet.
            why = (keep.failed if keep else "") or "a job's copy of the project is no longer whole"
            self.dialogs.tell("The queue was not saved", f"{at_risk} job{'s' * (at_risk != 1)} in the queue may be "
                              "missing the next time.", "The folder of the queue could not be written to while "
                              f"CleanFrame closed: {why}. Finished results are kept in any case.")
        self.batch_.close()
        self.work.close()
        self.hearing.close()
        self.player.close()
        self.film.close()
        self.waves.close()
        self.cuts.close()
        if self.engine:
            self.engine.close()
        for thread in (self._update_check, self._loader, self._reading):
            if thread:
                thread.wait(16000)
        if self.session:
            self.session.close()
        self._temp.cleanup()

    # -- opening
    @Slot(str)
    def open(self, path: str, video: str = "") -> None:
        path = QUrl(path).toLocalFile() if path.startswith("file:") else path
        if self._loader or not path:
            return
        if not Path(path).is_file():
            self.say(f"“{Path(path).name}” is not there any more.", action=f"recent.forget {path}",
                     button="Forget it", kind="warn")
            return
        path = os.path.abspath(path)
        if not self.may_discard():
            return
        self._remember()
        self.play.halt()
        self.store.setValue("folder", str(Path(path).parent))
        self._loader = Loader(path, video)
        self._loader.loaded.connect(self._loaded)
        self._loader.missing.connect(self._video_missing)
        self._loader.failed.connect(self._not_loaded)
        self._loader.start()
        self.told.emit()

    def _end_loading(self) -> str:
        loader, self._loader = self._loader, None
        loader.wait()
        self.told.emit()
        return loader.path

    def _not_loaded(self, text: str) -> None:
        self._end_loading()
        self.problem("Could not open", text)

    def _video_missing(self, was: str) -> None:
        self.dialogs.find_video(self._end_loading(), was)

    def _loaded(self, got: Opened) -> None:
        path = Path(self._end_loading())
        if self._closed:
            return
        if self.session:
            self.session.close()
        project = got.project
        self.info, self.index, self.project_path = got.info, got.index, got.saved_as
        self.project_id = project.id if project else uuid.uuid4().hex
        self._opened_format = project.opened_format if project else 0
        self._extra = project.extra if project else {}
        self.loop = project.loop if project else None
        self.part = project.export_range if project else None
        if project and not got.recovered and not got.queued:
            self.project_id = opening.tell_copies_apart(self.project_id, path)
        self.session = Session(self.project_id, got.info.path, self.project_path)
        self.limits = {k: getattr(project.process if project else ProcessSettings(), k) for k in self.limits}
        document = project.document if project else opening.new_document(
            got.info, got.index, opening.default_backend(self.store.value("backend", "")))
        document.markers = tuple(project.markers) if project else ()
        self._dirty, self.shown, self.encoders = got.recovered or got.queued, None, None
        self._notices = [n for n in self._notices if n.get("app")]  # Those about the video are over.
        self.noticesChanged.emit()
        self.player.set_compositor(None)
        self.view.open(got.info)
        self.work.open(project)
        self.batch_.forget()
        self.edit.open(document)
        self.tools.stop()
        self.tools.setProperty("size", max(4, got.info.height // 24))
        self.play.open()
        self.line.open()
        self.film.open(got.info, got.index)
        self.hearing.open(got.info, got.index)
        self.cuts.open(got.info, got.index)
        self.player.open(got.info, got.index)
        self.opened.emit()
        file = str(self.project_path or (got.info.path if got.queued else path))
        self._restore(self.recent.view_of(file))
        self.work.check()
        self.work.queue.compare(self.project_id, document)
        if not got.recovered:
            self.recent.note(file, got.info.path)
        for note in opening.notes(got.info):
            self.say(note, stay=True)
        if got.recovered:
            self.say("Recovered. Save the project to keep it.", action="save", button="Save", kind="warn")
        self.look_for_encoders()
        self.told.emit()

    def close_file(self) -> None:
        """Back to the first page. Everything that belongs to the video is let go."""
        if not self.may_discard():
            return
        self._remember()
        self.play.halt()
        self.info = self.index = self.shown = self.loop = self.part = None
        self._dirty, self.project_path = False, None
        self.player.set_compositor(None)
        self.player.unload()
        self.film.open(None, None)
        self.hearing.open(None, None)
        self.cuts.open(None, None)
        self.view.open(None)
        self.work.open(None)
        self.batch_.forget()
        self.edit.open(None)
        self.play.open()
        self.line.open()
        if self.session:
            self.session.close()
            self.session = None
        self._rescue = None
        self._notices = [n for n in self._notices if n.get("app")]  # Those about the video are over.
        self.noticesChanged.emit()
        self.opened.emit()
        self.pictureChanged.emit()

    def _remember(self) -> None:
        """How the open file is looked at, for the next time."""
        if self.info is None or (self.project_path and self.project_path.parent == paths.sessions_dir()):
            return
        v, t = self.view, self.line.view
        self.recent.note(str(self.project_path or self.info.path), self.info.path, {
            "frame": self.play.position, "fit": v.fitted, "zoom": v._zoom, "center": list(v.center.toTuple()),
            "begin": t.begin, "pps": t.pps, "area": self.edit.document.current, "look": v._mode})

    def _restore(self, view: dict) -> None:
        try:
            if not view.get("fit", True):
                from PySide6.QtCore import QPointF

                self.view.fitted, self.view._zoom = False, float(view["zoom"])
                self.view.center = QPointF(*map(float, view["center"]))
                self.view._settle()
            look = view.get("look", "cleaned")  # A black picture with a few lines would only puzzle at the start.
            self.view.setProperty("compare", "cleaned" if look in ("difference", "original") else look)
            if view.get("pps"):
                self.line.view.pps, self.line.view.begin = float(view["pps"]), float(view["begin"])
                self.line.view.settle()
                self.line.changed.emit()
            self.edit.select(int(view.get("area", self.edit.document.current)))
            if frame := min(max(0, int(view.get("frame", 0))), len(self.index) - 1):
                self.play.seek(frame)
        except (KeyError, TypeError, ValueError):
            log.info("The last view could not be restored", exc_info=True)

    # -- the project
    def project(self) -> Project:
        doc = self.edit.document
        d = doc.defaults
        out = Project(self.info.identity(), (self.info.width, self.info.height), doc, d.refine,
                      ProcessSettings(backend=d.backend, context=d.context, window=d.window, **self.limits),
                      self.work.exports or ExportSettings(), id=self.project_id, previews=list(self.work.previews),
                      markers=list(doc.markers), loop=self.loop, export_range=self.part, extra=self._extra)
        out.opened_format = self._opened_format or out.opened_format
        return out

    @property
    def dirty(self) -> bool:
        return self._dirty

    @dirty.setter
    def dirty(self, on: bool) -> None:
        if on != self._dirty:
            self._dirty = on
            self.told.emit()

    def touch(self) -> None:
        """Something that is saved but changes no result: markers, the loop range."""
        self.dirty = True
        self._keep.start()

    def save(self, choose: bool = False) -> bool:
        path = self.project_path
        if path is None or choose:
            name = self.dialogs.project_name()
            if not name:
                return False
            path = Path(name)
        if self.project_path and path != self.project_path:  # A second project from now on.
            self.project_id = opening.new_identity(self.project_id)
            self.session.close()
            self.session = Session(self.project_id, self.info.path, path)
        project = self.project()
        try:
            project.save(path)
        except OSError as exc:
            self.problem("Not saved", f"The project could not be saved.\n\n{exc}")
            return False
        self.project_path, self._opened_format, self._dirty = path, project.opened_format, False
        self.session.saved(path)
        opening.remember_place(self.project_id, path)
        self._remember()
        self.say(f"Saved {path.name}", kind="done")
        self.told.emit()
        self.opened.emit()
        return True

    def may_discard(self) -> bool:
        doc = self.edit.document
        if not self._dirty or doc is None or not (doc.used_layers() or doc.markers):
            return True
        choice = self.dialogs.save_first()
        return self.save() if choice == "save" else choice == "drop"

    # -- pictures from the player
    def _show(self, shown: Shown) -> None:
        if self.info is None or shown.index >= len(self.index):
            self.player.drawn()
            return
        if self._undrawn:  # It took the place of one that is never drawn, which the player would wait for forever.
            self.player.drawn()
        self.shown, self._undrawn = shown, True
        self.play.follow(shown.index)
        self.edit.follow()
        self.pictureChanged.emit()

    def picture_drawn(self) -> None:
        if self._undrawn:
            self._undrawn = False
            self.player.drawn()

    def _moved(self) -> None:
        self.line.headChanged.emit()
        self.line.follow()

    def _play_state(self) -> None:
        self.film.calm = self.play.playing
        self.waves.rest(self.play.playing)
        self.cuts.rest(self.play.playing)
        if not self.play.playing:
            self.line._film.start()
        self.edit.maskChanged.emit()

    def _pref_changed(self, name: str) -> None:
        if name.startswith("color_") or name.endswith("_opacity"):
            self.view.changed.emit()
        elif name.startswith("lens_"):
            self.view.set_lens(None, self.prefs.get("lens_zoom"), self.prefs.get("lens_docked"),
                               self.prefs.get("lens_grid"))
        elif name == "loop":
            self.play.restart()
            self.play.stateChanged.emit()
            self.line.canvas_changed.emit()
        elif name.startswith("wave"):
            self.waves.switch(self.prefs.get("wave"))
            self.line.changed.emit()
        elif name in ("scenes", "overview"):
            self.line.changed.emit()
        elif name in ("centered", "follow"):
            self.line.follow()

    # -- messages
    def say(self, text: str, *, action: str = "", button: str = "", kind: str = "info", stay: bool = False,
            app: bool = False) -> None:
        """A message that does not interrupt. ``action`` is a command that helps. ``kind``: info, done, warn, error.
        ``app``: it is about CleanFrame and not about the open video, so opening another one does not end it."""
        self._notices = [n for n in self._notices if n["text"] != text and not (kind == "info" == n["kind"]
                                                                                and not n["stay"])][-2:]
        number = next(self._numbers)
        self._notices.append({"id": number, "text": text, "action": action, "button": button, "kind": kind,
                              "stay": stay, "app": app})
        self.noticesChanged.emit()
        if not stay:
            QTimer.singleShot(SOON + 40 * len(text), self, lambda: self.dismiss(number))

    @Slot(int)
    def dismiss(self, number: int) -> None:
        left = [n for n in self._notices if n["id"] != number]
        if len(left) != len(self._notices):
            self._notices = left
            self.noticesChanged.emit()

    @Slot(int)
    def answer(self, number: int) -> None:
        """The button of a message was used."""
        notice = next((n for n in self._notices if n["id"] == number), None)
        if notice:
            self.dismiss(number)
            if notice["action"].startswith("recent.forget "):
                self.recent.forget(notice["action"].partition(" ")[2])
            else:
                self.commands.run(notice["action"])

    def problem(self, title: str, text: str) -> None:
        head, _, rest = text.partition("\n\n")
        log.warning("%s: %s", title, text)
        self.dialogs.tell(title, head, rest)

    def ready(self, backend: str) -> bool:
        """Whether an engine is installed. Remembered, because this is asked all the time and looks at files."""
        if backend not in self._ready:
            self._ready[backend] = opening.usable(backend)
        return self._ready[backend]

    def _guide_soon(self) -> None:
        if not self._guiding.isActive() and not self.play.playing:
            self._guiding.start()

    def _look_around(self) -> None:
        now = self.guide()
        if now != self._guide:
            self._guide = now
            self.guideChanged.emit()

    def guide(self) -> dict:
        """The one thing that is most useful to know right now, and what to do about it."""
        def tip(text: str, action: str = "", button: str = "", kind: str = "info") -> dict:
            return {"text": text, "action": action, "button": button, "kind": kind}

        if self.info is None:
            return tip("")
        doc, edit, view, work, at = self.edit.document, self.edit, self.view, self.work, self.play.position
        layer, tool = doc.layer, self.tools.tool
        engine = doc.settings_of(layer).backend
        painting = tool in (*ROUND, *OUTLINES)
        state = work.found.overall[at] if work.found.overall is not None and at < len(work.found.overall) else 0
        t = self.index.time
        if work.queue.held.startswith("The processing"):
            return tip("The processing engine is not running, so the queue waits.", "queue.release", "Start it",
                       "error")
        if self.tools.points:
            return tip(self.tools.about)
        if text := work.misfit():
            return tip(text, "undo", "Undo", "warn")
        if layer.locked and painting:
            return tip(f"“{layer.name}” is locked, so it cannot be changed.", "lock", "Unlock", "warn")
        if not any(not x.is_empty() for x in doc.layers):
            text = "Go to a frame where the unwanted thing is visible, then paint over all of it, with its "\
                   "outline and shadow."
            if any(Path(i["path"]).suffix == ".cleanframe" for i in self.recent.items):
                return tip(text, "areas.load", "Or use areas of another project")
            return tip(text)
        devices = self.engine.hardware.get("devices") if self.engine else None
        if devices and self.limits["device"] not in ("auto", *devices):
            return tip("This project asks for the graphics card, which cannot be used here.", "device.auto",
                       "Use what is there", "warn")
        if not layer.enabled:
            return tip(f"“{layer.name}” is switched off, so previews and exports leave it out.", "area.on",
                       "Switch on", "warn")
        if not self.ready(engine):
            return tip(f"{BACKENDS[engine].name} is not installed, so this area cannot be cleaned.", "components",
                       "Open AI components", "warn")
        if not layer.start <= at < layer.stop:
            return tip(f"“{layer.name}” is active from {clock(t(layer.start))} to {clock(t(layer.stop))}.",
                       "area.goto", "Go to its start")
        if edit.masksOn == "off" and painting:
            return tip("Masks are hidden.", "masks", "Show them")
        if view._mode in ("split", "stack", "side", "difference") and state == 1:
            return tip("This frame has not been cleaned yet, so there is nothing to compare.", "preview", "Preview")
        if view._mode == "original" and state == 3:
            return tip("This is the original. The cleaned version of this frame is ready.", "view.cleaned", "Show it")
        kept = edit.selected["kept"]
        if kept and painting:
            return tip(f"{kept:,} painted pixels are protected, so whatever is there stays visible.")
        if text := work.report or previews.unfinished(work.found, work.preview):
            return tip(text, *(("preview", "Preview") if "not finished" in text else ("", "")))
        return tip(self.tools.about)

    # -- hardware
    def components_changed(self) -> None:
        self._ready.clear()
        self.edit.refresh()
        self.told.emit()

    def _engine_ready(self, hardware: dict) -> None:
        tip = "\n".join(f"{k}: {v}" for k, v in hardware.items())
        if hardware.get("problem"):
            state = ("The AI engine does not work", "error")
        elif hardware.get("gpu"):
            state = (hardware["gpu"], "done")
        elif hardware.get("torch"):
            state = ("AI runs on the processor, slowly", "warn")
        else:
            state = ("No AI engine is installed", "warn")
        self._hardware = (state[0], tip, state[1])
        self.components_changed()
        self.work.queue.next()
        if self.info and self.encoders is None:
            self.look_for_encoders()

    def _engine_broken(self, detail: str) -> None:
        self._hardware = ("The processing engine does not start", detail, "error")
        self.say("The processing engine does not start. AI components can check and repair it.", action="components",
                 button="Open AI components", kind="error", stay=True)
        self.components_changed()

    def look_for_encoders(self, then=None) -> None:
        if self.info is None or self.engine is None:
            return
        path = self.info.path

        def done(reply: dict) -> None:
            if self.info and self.info.path == path:
                self.encoders = reply["encoders"]
                if then:
                    then()

        self.engine.request("encoders", pix_fmt=planar_format(self.info.pix_fmt),
                            size=[self.info.width, self.info.height], done=done,
                            failed=lambda m, h: self.problem("Export", f"{m}\n\n{h}") if then else None)

    # -- small things
    def escape(self) -> None:
        if not self.tools.stop():
            self.escaped.emit()

    @Slot(str)
    def go(self, text: str) -> None:
        frame = self.play.read(text) if self.info else None
        if frame is None:
            return self.say("Type a time such as 1:23.5, or a frame such as f120.")
        return self.play.seek(frame)

    @Slot(str, result=str)
    def badName(self, pattern: str) -> str:  # noqa: N802
        return targets.wrong(pattern)

    @Slot(str, result=str)
    def sampleName(self, pattern: str) -> str:  # noqa: N802
        name = Path(self.info.path).stem if self.info else "Holiday"
        return targets.fill(pattern, name=name, project=self.project_path.stem if self.project_path else name,
                            range=targets.range_name(83, 93.5), height="1080p", codec="hevc", quality="high") + ".mp4"

    nameFields = Property(str, lambda _s: ", ".join(f"{{{f}}}" for f in targets.FIELDS), constant=True)  # noqa: N815

    def watch_part(self) -> None:
        """Play what an export would contain, again and again."""
        self.play.seek(self.part[0])
        self.play.setLoop("part")
        self.play.play()

    def next_view(self) -> None:
        order = ("cleaned", "original", "split")
        now = self.view._mode
        self.view.setProperty("compare", order[(order.index(now) + 1) % 3] if now in order else "cleaned")

    @Slot(str)
    def show_masks(self, which: str) -> None:
        self.view.setProperty("masks", which)
        self.edit.setProperty("masksOn", "auto" if which == "all" else "on")
        self.edit.follow()
        self.edit.maskChanged.emit()

    def lens(self, power: float) -> None:
        self.prefs.set("lens_zoom", float(power))
        self.view.set_lens(True)

    def focus_area(self) -> None:
        x, y, w, h = cv2.boundingRect(self.edit.document.layer.bitmap)
        self.view.show_rect(x, y, max(1, w), max(1, h))

    def mark(self) -> None:
        self.markerWanted.emit(self.line.addMarker())

    def copy_text(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)
        self.say(f"Copied {text}")

    def reveal(self, path: str) -> None:
        """Show a file in the system's file manager."""
        if sys.platform == "win32" and Path(path).exists():
            subprocess.Popen(f'explorer /select,"{Path(path)}"')
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))

    def show_logs(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(paths.logs_dir())))

    def _read_frame(self, then) -> None:
        if self._reading and self._reading.isRunning():
            return
        cleaned = self.view.mode != "original"
        self._reading = Reading(self.info, self.index, self.play.position,
                                self.work.found.compositor if cleaned else None)
        self._reading.ready.connect(then, Qt.ConnectionType.QueuedConnection)
        self._reading.failed.connect(lambda text: self.problem("Not saved", text))
        self._reading.start()

    def save_frame(self) -> None:
        from .dialogs import PNG

        source = Path(self.info.path)
        name = self.dialogs.pick("Save this frame", str(source.with_name(
            f"{source.stem} - frame {self.play.position + 1}.png")), PNG, save=True)

        def write(image) -> None:
            guard.check(name)  # Qt writes the file itself, which Python does not see.
            if image.save(name, "PNG"):
                self.say(f"Saved {Path(name).name}", kind="done")
            else:
                self.problem("Not saved", "The picture could not be saved there.")

        if name:
            self._read_frame(write)

    def copy_frame(self) -> None:
        def copy(image) -> None:
            QGuiApplication.clipboard().setImage(image)
            self.say(f"Copied frame {self.play.position + 1}, {image.width()} × {image.height()}", kind="done")

        self._read_frame(copy)

    def workspace(self, name: str) -> None:
        self.prefs.set("workspace", name)
        for key, value in LAYOUTS[name].items():
            self.prefs.set(key, value)
        if name in OPENED:
            self.prefs.set("sections", {**self.prefs.get("sections"), **OPENED[name]})
        if name == "precision" and self.info:
            self.view.set_lens(True)
        elif name != "precision":
            self.view.set_lens(False)
        if name == "review" and self.info:
            self.tools.setProperty("tool", "hand")
            self.view.setProperty("compare", "split")
        elif self.view._mode == "split" and name in ("standard", "precision"):
            self.view.setProperty("compare", "cleaned")
        if name in ("standard", "precision") and self.tools.tool == "hand":
            self.tools.setProperty("tool", "brush")

    def reset_layout(self) -> None:
        self.prefs.reset("density", "sections")
        self.workspace("standard")

    def switch(self) -> None:
        """Close this window and open the classic one, now and from now on."""
        if not self.dialogs.ask("Switch to the classic window?", "CleanFrame opens the classic window now and "
                                "when you start it again.", "Switch",
                                detail="Its More menu brings you back here. Projects and finished "
                                       "results work in both."):
            return
        if self.info and self._dirty and not self.may_discard():
            return
        self._dirty = False
        self.store.setValue("interface", "classic")
        self.restart = ["--legacy", *([str(self.project_path or self.info.path)] if self.info else [])]
        self.dialogs.window.close()

    @Slot(str, "QVariant")
    def limit(self, name: str, value) -> None:
        """Where and with how much memory to work. Finished results stay valid."""
        if name in ("stand_in_limit",):
            value = int(value)
        if self.limits.get(name) != value:
            self.limits[name] = value
            self.touch()
            self.opened.emit()
            if name in ("strict_input", "stand_in_limit"):  # They decide which finished results count.
                self.work.check()

    @Slot()
    def resetColors(self) -> None:  # noqa: N802
        self.prefs.reset(*(n for n in DEFAULTS if n.startswith("color_") or n.endswith("_opacity")))

    # -- for QML
    def _media(self) -> dict:
        if self.info is None:
            return {"open": False, "name": "", "title": "", "size": "", "rate": "", "more": "", "project": False,
                    "devices": ["auto"], "limits": self.limits}
        w, h = self.info.display_size
        rate = f"{self.info.frame_rate:.5g} fps"
        about = [Path(self.info.path).name, f"{w} × {h}, {rate}{', variable' if self.index.is_variable else ''}",
                 f"{self.info.codec}, {self.info.bit_depth} bit {self.info.hdr}".strip(),
                 f"{clock(self.index.duration)}, {len(self.index):,} frames"]
        if self.info.audio:
            about.append(f"{len(self.info.audio)} audio track(s), copied unchanged on export")
        devices = self.engine.hardware.get("devices", []) if self.engine else []
        return {"open": True, "name": Path(self.info.path).name, "project": self.project_path is not None,
                "title": self.project_path.stem if self.project_path else Path(self.info.path).stem,
                "size": f"{w} × {h}", "rate": f"{rate}{' VFR' if self.index.is_variable else ''}",
                "more": "\n".join(about), "devices": ["auto", *devices], "limits": dict(self.limits)}

    @Slot(result="QVariantList")
    def facts(self) -> list[dict]:
        """Everything worth knowing about the open video and its project."""
        if self.info is None:
            return []
        i, doc, path = self.info, self.edit.document, Path(self.info.path)
        w, h = i.display_size
        shown = f"{w} × {h}" + ("" if (w, h) == (i.width, i.height) else f", stored as {i.width} × {i.height}")
        video = [("File", path.name), ("Folder", str(path.parent)), ("Picture", shown),
                 ("Frame rate", f"{i.frame_rate:.5g} fps{', variable' if self.index.is_variable else ''}"),
                 ("Length", f"{clock(self.index.duration)}, {len(self.index):,} frames"),
                 ("Codec", f"{i.codec}, {i.bit_depth} bit {i.hdr}".strip())]
        if path.is_file():
            video.insert(2, ("Size", size_text(path.stat().st_size)))
        sound = [(f"Track {n}", ", ".join(x for x in (t["name"].partition(". ")[2], t["note"]) if x))
                 for n, t in enumerate(self.hearing.tracks, 1)]
        found = self.work.found
        project = [("File", str(self.project_path) if self.project_path else "Not saved yet"),
                   ("State", "Changes are not saved" if self._dirty else "Saved" if self.project_path else "New"),
                   ("Areas", f"{len(doc.layers)}, {len(doc.used_layers())} in use"),
                   ("Finished", self.work.coverage["text"])]
        for layer in doc.used_layers():
            state = found.areas.get(layer.id)
            if state is not None:
                project.append((layer.name, "finished" if state.done == state.needed else
                                f"{state.done:,} of {state.needed:,} frames finished"))
        if self.part:
            project.append(("Export range", self.line._part_text()))
        if self.work.last_export:
            project.append(("Last export", self.work.last_export))
        parts = [("Video", video), *([("Sound", sound)] if sound else []), ("Project", project)]
        return [{"title": t, "rows": [{"name": n, "value": v} for n, v in rows]} for t, rows in parts]

    @Slot()
    def revealProject(self) -> None:  # noqa: N802
        if self.project_path:
            self.reveal(str(self.project_path))

    def look_for_rescue(self) -> None:
        self._rescue = None
        self.told.emit()

    def _app(self) -> dict:
        text, tip, kind = self._hardware
        if self.info is None and self._rescue is None:
            self._rescue = bool(recoverable())
        return {"version": __version__, "hardware": text, "hardwareTip": tip, "hardwareKind": kind,
                "loading": Path(self._loader.path).name if self._loader else "", "dirty": self._dirty,
                "recoverable": bool(self._rescue) and self.info is None,
                "setup": runtimes.managed() and not runtimes.ready(), "update": self.new_version}

    media = Property("QVariantMap", _media, notify=opened)
    status = Property("QVariantMap", _app, notify=told)
    notices = Property("QVariantList", lambda s: s._notices, notify=noticesChanged)
    tip = Property("QVariantMap", lambda s: s._guide or {"text": "", "action": "", "button": "", "kind": "info"},
                   notify=guideChanged)
    program = Property(str, lambda _: about.name(), constant=True)
    look = Property(QObject, lambda s: s.view, constant=True)
    paint = Property(QObject, lambda s: s.edit, constant=True)
    hand = Property(QObject, lambda s: s.tools, constant=True)
    time = Property(QObject, lambda s: s.play, constant=True)
    sound = Property(QObject, lambda s: s.hearing, constant=True)
    strip = Property(QObject, lambda s: s.line, constant=True)
    scenes = Property(QObject, lambda s: s.cuts, constant=True)
    spot = Property(QObject, lambda s: s.spot_, constant=True)
    batch = Property(QObject, lambda s: s.batch_, constant=True)
    jobs = Property(QObject, lambda s: s.work, constant=True)
    cmd = Property(QObject, lambda s: s.commands, constant=True)
    files = Property(QObject, lambda s: s.recent, constant=True)
    likes = Property(QObject, lambda s: s.prefs.map, constant=True)
    toolList = Property("QVariantList", lambda _s: [t[0] for t in TOOLS], constant=True)  # noqa: N815
    tokens = Property("QVariantMap", lambda _s: TOKENS, constant=True)
    icons = Property("QVariantMap", lambda _s: ICONS, constant=True)
