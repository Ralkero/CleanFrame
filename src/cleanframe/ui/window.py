"""The main window's behaviour: ties the picture, timeline, panel and inference process together."""

from __future__ import annotations

import tempfile
import time
import uuid
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import QSettings, QThread, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QFileDialog, QMessageBox

from .. import paths, updates
from ..backends.registry import BACKENDS
from ..components import runtimes
from ..errors import CleanFrameError
from ..masks import AreaSettings, MaskDocument, RefineSettings
from ..media import FrameIndex, MediaInfo, planar_format, probe
from ..models import installed
from ..pipeline.resolve import runs_of
from ..pipeline.store import Library, read_json, write_json
from ..project import ProcessSettings, Project
from . import setup, theme
from .about import AboutDialog
from .chrome import TOOLS, Chrome
from .components import ComponentsDialog
from .dialogs import ExportDialog, ask, reveal, tell
from .engine import Engine
from .player import Player, Shown
from .results import Found, Results
from .session import Session, recoverable, saved_as_of
from .storage import RecoverDialog, StorageDialog, size_text
from .timeline import BUSY, FAILED, clock
from .updates import Check, UpdateDialog, use_betas

VIDEO_FILTER = ("Videos and projects (*.cleanframe *.mp4 *.mkv *.mov *.avi *.webm *.m4v *.ts *.m2ts *.mpg *.mpeg "
                "*.wmv *.flv);;All files (*)")
PROJECT_FILTER = "CleanFrame project (*.cleanframe)"


SHORTCUTS = (
    ("Ctrl+O, Ctrl+S, Ctrl+E", "Open, save project, export"),
    ("Space", "Play or pause"), ("← →", "One frame back or forward (Shift: one second)"),
    ("Home, End", "First, last frame"),
    *((key, text) for _, text, key in TOOLS), ("[ ]", "Smaller, larger brush (or Shift + mouse wheel)"),
    ("Ctrl+Z, Ctrl+Shift+Z", "Undo, redo"), ("Delete", "Clear this area's paint"),
    ("I, O", "Removal starts here, ends here"), ("P", "Preview a clip, reusing everything finished"),
    ("Shift+P", "Preview only the selected area"), ("Ctrl+P", "Update every preview that is out of date"),
    ("Ctrl+← →", "Previous, next preview"), ("L", "Lock or unlock the selected area"),
    ("V", "Show or hide the selected area"), ("C", "Cleaned, original, compare"),
    ("M", "Show or hide paint"), ("F, 1", "Fit to window, full size"), ("Mouse wheel", "Zoom"),
    ("Esc", "Cancel"),
)


class Loader(QThread):
    """Reads a video's details without blocking the window."""

    loaded = Signal(object, object, object)
    failed = Signal(str)
    missing = Signal(str)  # The project's video is not where it was.

    def __init__(self, path: str, video: str = "") -> None:
        super().__init__()
        self.path, self.video = path, video

    def run(self) -> None:
        try:
            project, path = None, self.path
            if path.lower().endswith(".cleanframe"):
                project = Project.load(Path(path))
                path = self.video or self._find(project)
                if not path:
                    return self.missing.emit(project.source["path"])
            info, index = probe(path)
            if project:
                self._check(project, info, index)
            self.loaded.emit(info, index, project)
        except CleanFrameError as exc:
            self.failed.emit(exc.full_text())
        except Exception as exc:
            self.failed.emit(f"This file could not be opened.\n\nDetails: {type(exc).__name__}: {exc}")

    def _find(self, project: Project) -> str:
        """Where the video was, or next to the project if both were moved."""
        old = Path(project.source["path"])
        return next((str(p) for p in (old, Path(self.path).with_name(old.name)) if p.is_file()), "")

    @staticmethod
    def _check(project: Project, info: MediaInfo, index: FrameIndex) -> None:
        before = project.source.get("fingerprint")
        # Projects of version 0.1 only knew the size, so the number of frames and the picture size have to do.
        same = before == info.fingerprint if before else project.source["size"] == info.size_bytes
        if not same or project.document.n_frames != len(index) or project.size != (info.width, info.height):
            raise CleanFrameError("This is not the video that the project was made with.",
                                  f"Its content is different:\n{info.path}\n\nRestore the original file. The project "
                                  "and its finished results have not been changed.")


class Window(Chrome):
    def __init__(self) -> None:
        super().__init__()
        self.settings = QSettings(str(paths.home() / "settings.ini"), QSettings.Format.IniFormat)
        self.info: MediaInfo | None = None
        self.index: FrameIndex | None = None
        self.document: MaskDocument | None = None
        self.position = 0
        self.playing = False
        self.limits: dict = {}  # Device and memory limit, for all areas.
        self.previews: list[tuple[int, int]] = []  # Every range that was previewed, oldest first.
        self.preview: tuple[int, int] | None = None  # The one that was made last.
        self.found = Found()
        self.session: Session | None = None
        self.project_id, self._opened_format = "", 0
        self.active_job: dict = {}  # What the running job covers: ranges, areas and the runs it is busy with.
        self.trouble: list[tuple[int, int]] = []  # Where the last job failed.
        self._report = ""  # What the last preview did, until something changes.
        self._play_after = 0  # Start playing when this question about results has been answered.
        self.job = ""
        self._releases: list | None = None
        self._update_check: Check | None = None
        self.paused = False
        self._paused_at = 0.0
        self._stage = ("", 0.0)
        self._loader: Loader | None = None
        self._refresh = QTimer(self, singleShot=True, interval=300)  # Looks up results while a job adds them.
        self._refresh.timeout.connect(self._check_results)
        self._project_path: Path | None = None
        self._dirty = False
        self._temp = tempfile.TemporaryDirectory(prefix="cleanframe-", ignore_cleanup_errors=True)
        self.engine = Engine()
        self.player = Player()
        self.results = Results()
        self._connect()
        self._shortcuts()
        self._enable()
        unsaved = recoverable()
        self.recover_button.setVisible(bool(unsaved))
        if any(r.crashed for r in unsaved):
            self.hero.setText("CleanFrame did not close normally last time")

    def started(self) -> None:
        """The window is on screen."""
        if setup.wanted(self.settings):
            setup.offer(self, self.show_setup)
        if self.settings.value("updates/auto", False, type=bool) and updates.due():
            QTimer.singleShot(8000, self, self._look_for_updates)  # Starting up comes first.

    def _connect(self) -> None:
        self.results.found.connect(self._found)
        self.results.damaged.connect(self._damaged)
        self.recover_button.clicked.connect(self.recover)
        self.coverage_of.currentIndexChanged.connect(lambda: self._show_coverage())
        self.timeline.describe = self._describe_frame
        self.engine.ready.connect(self._show_hardware)
        self.engine.broken.connect(self._engine_broken)
        self.player.shown.connect(self._shown)
        self.player.failed.connect(lambda text: self._problem("Playback problem", text))
        self.player.stopped.connect(self._stopped)

        self.open_big.clicked.connect(self.choose_video)
        self.open_button.clicked.connect(self.choose_video)
        self.save_button.clicked.connect(lambda: self.save_project())
        self.models_button.clicked.connect(lambda: self.show_models())
        self.export_button.clicked.connect(self.export)
        self.undo_button.clicked.connect(lambda: self.undo())
        self.redo_button.clicked.connect(self.redo)
        self.pause_button.clicked.connect(self.toggle_pause)
        self.cancel_button.clicked.connect(self.cancel)

        for text, action in (("Save project as…", lambda: self.save_project(True)),
                             ("Storage…", self.show_storage),
                             ("Recover unsaved work…", self.recover),
                             ("Save paint as a picture…", self.export_mask),
                             ("Use a picture as paint…", self.import_mask),
                             ("Keyboard shortcuts", self.show_shortcuts),
                             ("", None),
                             ("Set up CleanFrame…", self.show_setup),
                             ("AI components…", lambda: self.show_models()),
                             ("Check for updates…", lambda: self.show_updates()),
                             ("Open the logs folder", lambda: reveal(str(paths.logs_dir() / "app.log"))),
                             ("About CleanFrame…", lambda: self.show_about())):
            entry = self.more_menu.addAction(text, action) if text else self.more_menu.addSeparator()
            if text in ("Save project as…", "Save paint as a picture…", "Use a picture as paint…"):
                self.more_menu.aboutToShow.connect(lambda e=entry: e.setEnabled(self.info is not None))
        self.setup_button.clicked.connect(self.show_setup)
        self.update_button.clicked.connect(lambda: self.show_updates(self._releases))

        self._menus()
        v = self.viewport
        v.refused.connect(self._locked)
        v.edit_started.connect(self._checkpoint)
        v.edited.connect(self._painted_on)
        v.zoomed.connect(lambda z: self.zoom.setText(f"{z:.0%}"))
        v.brush_changed.connect(self._brush_from_viewport)
        v.polygon_active.connect(lambda on: self._status(
            "Click to add corners. Click the first corner, or right-click, to finish. Esc cancels." if on else ""))
        self.brush.valueChanged.connect(v.set_brush)
        self.show_mask.toggled.connect(self._mask_visible)
        self.opacity.valueChanged.connect(self._opacity)
        self.compare.currentIndexChanged.connect(self._compare)
        self.zoom.clicked.connect(lambda: v.set_zoom(1.0))
        self.fit.clicked.connect(v.fit)

        self.timeline.sought.connect(self.seek)
        self.timeline.range_edit_started.connect(self._checkpoint)
        self.timeline.range_changed.connect(self._set_range)
        self.back.clicked.connect(lambda: self.step(-1))
        self.forward.clicked.connect(lambda: self.step(1))
        self.play_button.clicked.connect(self.toggle_play)
        self.speed.currentIndexChanged.connect(lambda: self._play_from(self.position) if self.playing else None)

        p = self.panel
        p.area_selected.connect(self._select_area)
        p.area_toggled.connect(self._toggle_area)
        p.area_shown.connect(self._show_area)
        p.area_locked.connect(self._lock_area)
        p.area_renamed.connect(self._rename_area)
        p.own_settings.connect(self._own_settings)
        p.limits_changed.connect(self._limits_changed)
        p.add_area.connect(lambda: self._area_action("add_layer"))
        p.copy_area.connect(lambda: self._area_action("duplicate_layer"))
        p.delete_area.connect(self._delete_area)
        p.clear_area.connect(self._clear)
        p.set_start.connect(self._starts_here)
        p.set_stop.connect(self._ends_here)
        p.whole_video.connect(lambda: self._set_range(0, len(self.index), record=True))
        p.settings_changed.connect(self._settings_changed)
        p.preview_clip.connect(lambda: self.preview_clip())
        p.preview_frame.connect(self.preview_frame)
        p.open_models.connect(lambda: self.show_models())

    def _menus(self) -> None:
        def fill(menu, entries) -> dict:
            out = {}
            for entry in entries:
                if entry is None:
                    menu.addSeparator()
                else:
                    text, tip, action = entry
                    out[text] = menu.addAction(text, action)
                    out[text].setToolTip(tip or text)
            menu.setToolTipsVisible(True)
            return out

        def me() -> list[str]:
            return [self.document.layer.id]

        self.menu_actions = fill(self.panel.area_menu, (
            ("Rename", "", lambda: self.panel.row(self.document.current).rename()),
            ("Duplicate", "", lambda: self._area_action("duplicate_layer")),
            ("Use its settings for all areas", "Areas that are locked are left alone", self._share_settings),
            None,
            ("Preview this area", "Around the playhead (Shift+P)", lambda: self.preview_clip(areas=me())),
            ("Render this area again", "Even if it is finished", lambda: self.preview_clip(areas=me(), force=True)),
            None,
            ("Clear its results here…", "In the preview under the playhead", lambda: self.clear("area here")),
            ("Clear all its results…", "Everywhere in the video, earlier versions included",
             lambda: self.clear("area")),
            None,
            ("Delete area", "Its results are kept, so undo brings it back complete", self._delete_area)))
        self.menu_actions |= fill(self.panel.clip_menu, (
            ("Preview all active areas", "Around the playhead (P). Reuses everything finished.",
             lambda: self.preview_clip()),
            ("Preview selected area only", "Shift+P", lambda: self.preview_clip(areas=me())),
            ("Update all previews", "Render what is new or changed in every preview made so far (Ctrl+P)",
             self.preview_everywhere),
            None,
            ("Render selected area again", "Even if it is finished", lambda: self.preview_clip(areas=me(), force=True)),
            ("Render everything here again", "All areas, even if they are finished",
             lambda: self.preview_clip(force=True)),
            None,
            ("Clear this preview…", "All areas, in the preview under the playhead", lambda: self.clear("here")),
            ("Clear all previews…", "All finished results of this project", lambda: self.clear("project"))))

    def _shortcuts(self) -> None:
        def on(keys, action, always: bool = False) -> None:
            for key in keys if isinstance(keys, tuple) else (keys,):
                shortcut = QShortcut(QKeySequence(key), self)
                shortcut.activated.connect(lambda a=action: a() if always or self.info else None)

        def second(sign: int) -> None:
            self.step(sign * max(1, round(self.info.frame_rate)))

        on("Ctrl+O", self.choose_video, True)
        on("Ctrl+S", self.save_project)
        on("Ctrl+E", self.export)
        on("Ctrl+Z", self.undo)
        on(("Ctrl+Shift+Z", "Ctrl+Y"), self.redo)
        on("Space", self.toggle_play)
        on("Left", lambda: self.step(-1))
        on("Right", lambda: self.step(1))
        on("Shift+Left", lambda: second(-1))
        on("Shift+Right", lambda: second(1))
        on("Home", lambda: self.seek(0))
        on("End", lambda: self.seek(len(self.index) - 1))
        for name, _, key in TOOLS:
            on(key, lambda n=name: self.tool_buttons[n].click())
        on("[", lambda: self.viewport.set_brush(int(self.viewport.brush / 1.15)))
        on("]", lambda: self.viewport.set_brush(int(self.viewport.brush * 1.15) + 1))
        on("I", self._starts_here)
        on("O", self._ends_here)
        on("P", lambda: self.preview_clip())
        on("Shift+P", lambda: self.preview_clip(areas=[self.document.layer.id]))
        on("Ctrl+P", self.preview_everywhere)
        on("Ctrl+Left", lambda: self._jump(-1))
        on("Ctrl+Right", lambda: self._jump(1))
        on("L", lambda: self._lock_area(self.document.current, not self.document.layer.locked))
        on("V", lambda: self._show_area(self.document.current, not self.document.layer.visible))
        on("M", self.show_mask.toggle)
        on("C", lambda: self.compare.setCurrentIndex((self.compare.currentIndex() + 1) % 3))
        on("F", self.viewport.fit)
        on("1", lambda: self.viewport.set_zoom(1.0))
        on("Delete", self._clear)
        on("Esc", self._escape)

    # -- opening
    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls() and not self.job:
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.open(paths[0])

    def choose_video(self) -> None:
        if self.job:
            return self._status("Wait for the current job to finish, or cancel it, before opening another video.")
        name, _ = QFileDialog.getOpenFileName(self, "Open video or project", self.settings.value("folder", ""),
                                              VIDEO_FILTER)
        if name:
            self.open(name)

    def open(self, path: str, video: str = "") -> None:
        if self._loader or self.job or not self._may_discard():
            return
        self._stop_playing()
        self.settings.setValue("folder", str(Path(path).parent))
        self.pages.setCurrentIndex(0)
        self.hero.setText(f"Opening {Path(path).name}")
        self.open_big.setEnabled(False)
        self.loading.show()
        self.recover_button.hide()
        self._loader = Loader(path, video)
        self._loader.loaded.connect(self._loaded)
        self._loader.missing.connect(self._video_missing)
        self._loader.failed.connect(self._not_loaded)
        self._loader.start()

    def _end_loading(self) -> str:
        path = self._loader.path
        self._loader.wait()
        self._loader = None
        self.loading.hide()
        self.open_big.setEnabled(True)
        self.hero.setText("Drop a video here")
        return path

    def _not_loaded(self, text: str) -> None:
        self._end_loading()
        if self.info:
            self.pages.setCurrentIndex(1)
        self._problem("Could not open", text)

    def _video_missing(self, was: str) -> None:
        path = self._end_loading()
        if self.info:
            self.pages.setCurrentIndex(1)
        if ask(self, "Where is the video?", f"The video of this project is no longer at:\n{was}", "Find it…"):
            name, _ = QFileDialog.getOpenFileName(self, f"Find {Path(was).name}", str(Path(path).parent))
            if name:
                self.open(path, name)

    def _loaded(self, info: MediaInfo, index: FrameIndex, project: Project | None) -> None:
        path = Path(self._end_loading())
        if self.session:
            self.session.close()
        recovered = path.parent == paths.sessions_dir()
        self._project_path = saved_as_of(path) if recovered else path if project else None
        self.info, self.index = info, index
        self.project_id = project.id if project else uuid.uuid4().hex
        self._opened_format = project.opened_format if project else 0
        if project and not recovered:
            self._tell_copies_apart(path)
        self.session = Session(self.project_id, info.path, self._project_path)
        self.document = project.document if project else MaskDocument(info.width, info.height, len(index))
        self.player.set_compositor(None)
        self.previews = [tuple(r) for r in project.previews if r[1] <= len(index)] if project else []
        self.preview = self.previews[-1] if self.previews else None
        self.found, self.trouble, self._report, self.active_job = Found(), [], "", {}
        self.results.bad.clear()
        self.viewport.open(info, self.document)
        self.viewport.set_brush(max(8, info.height // 18))
        self.timeline.open(index)
        if project:
            self.panel.show_limits(project.process)
        else:
            refine = RefineSettings.for_height(info.height)
            self.document.defaults = AreaSettings(self._default_backend(), refine.expand, refine.feather)
        self.limits = self.panel.limits()
        w, h = info.display_size
        rate = f"about {info.frame_rate:.5g} fps, variable" if index.is_variable else f"{info.frame_rate:.5g} fps"
        self.title.setText(Path(info.path).name)
        self.title.setToolTip(f"{w}×{h}, {rate}, {info.codec}, {info.bit_depth}-bit {info.hdr}".strip())
        notes = list(info.warnings)
        if info.subtitles:
            notes.append(f"This video has {len(info.subtitles)} separate subtitle track(s). If those are the text you "
                         "want gone, no painting is needed: choose Export and untick “Keep separate subtitle tracks”.")
        self.banner_text.setText("\n".join(notes))
        self.banner.setVisible(bool(notes))
        self.pages.setCurrentIndex(1)
        self.position = 0
        self.player.open(info, index)
        self._dirty = recovered
        self._document_changed(dirty=False)
        self._status("Recovered. Save the project to keep it." if recovered else
                     "Move to a frame where the unwanted thing is visible, then paint over it.")
        self.viewport.setFocus()

    def _default_backend(self) -> str:
        """The last choice if it can run, else the best installed engine, else the one that needs nothing."""
        for backend in (self.settings.value("backend", ""), "propainter", "sttn", "lama"):
            if backend in BACKENDS and self._usable(backend):
                return backend
        return "opencv"

    # -- project
    def _project(self) -> Project:
        d = self.document.defaults
        process = ProcessSettings(backend=d.backend, context=d.context, window=d.window, **self.limits)
        out = Project(self.info.identity(), (self.info.width, self.info.height), self.document, d.refine, process,
                      id=self.project_id, previews=list(self.previews))
        out.opened_format = self._opened_format or out.opened_format
        return out

    def _place(self) -> Path:
        return Library().projects / f"{self.project_id}.place"

    def _tell_copies_apart(self, path: Path) -> None:
        """A project file that was copied outside the app gets its own identity, so that clearing results in one copy
        cannot take them from the other."""
        try:
            place = (read_json(self._place()) or {}).get("path")
            if (place and Path(place) != path and Path(place).is_file()
                    and Project.load(Path(place)).id == self.project_id):
                old, self.project_id = self.project_id, uuid.uuid4().hex
                Library().copy_record(old, self.project_id)
            write_json(self._place(), {"path": str(path)})
        except (CleanFrameError, OSError):
            pass  # Only bookkeeping. A missing results folder is reported when results are looked up.

    def save_project(self, choose: bool = False) -> bool:
        path = self._project_path
        if path is None or choose:
            name, _ = QFileDialog.getSaveFileName(self, "Save project",
                                                  str(Path(self.info.path).with_suffix(".cleanframe")), PROJECT_FILTER)
            if not name:
                return False
            path = Path(name)
        if self._project_path and path != self._project_path:  # A second project from now on.
            old, self.project_id = self.project_id, uuid.uuid4().hex
            try:
                Library().copy_record(old, self.project_id)
            except (CleanFrameError, OSError):
                pass
            self.session.close()
            self.session = Session(self.project_id, self.info.path, path)
        try:
            self._project().save(path)
        except OSError as exc:
            self._problem("Not saved", f"The project could not be saved.\n\n{exc}")
            return False
        self._project_path, self._dirty, self._opened_format = path, False, 0
        self.session.saved(path)
        try:
            write_json(self._place(), {"path": str(path)})
        except (CleanFrameError, OSError):
            pass
        self._status(f"Saved {path.name}")
        return True

    def export_mask(self) -> None:
        if self.document.layer.is_empty():
            return self._status("This area has no paint to save.")
        start = Path(self.info.path).with_name(f"{Path(self.info.path).stem} - {self.document.layer.name}.png")
        name, _ = QFileDialog.getSaveFileName(self, "Save paint as a picture", str(start), "PNG picture (*.png)")
        if name:
            self.save_mask(name)

    def save_mask(self, name: str) -> None:
        try:
            ok, data = cv2.imencode(".png", self.document.layer.bitmap)
            Path(name).with_suffix(".png").write_bytes(data.tobytes())
            self._status("Saved. White marks what is removed.")
        except OSError as exc:
            self._problem("Not saved", f"The picture could not be saved.\n\n{exc}")

    def import_mask(self) -> None:
        if self._locked():
            return
        name, _ = QFileDialog.getOpenFileName(self, "Use a picture as paint: white is removed",
                                              self.settings.value("folder", ""), "Pictures (*.png *.jpg *.bmp *.webp)")
        if name:
            self.load_mask(name)

    def load_mask(self, name: str) -> None:
        try:
            bitmap = cv2.imdecode(np.fromfile(name, np.uint8), cv2.IMREAD_GRAYSCALE)
        except (OSError, cv2.error):
            bitmap = None
        if bitmap is None:
            return self._problem("Not a picture", "This file could not be read as a picture.")
        self.document.replace_bitmap(bitmap)
        self._document_changed()
        self._status("" if bitmap.any() else "That picture is all black, so nothing is painted.")

    def show_shortcuts(self) -> None:
        rows = "".join(f"<tr><td style='padding-right:24px'><b>{k}</b></td><td>{t}</td></tr>" for k, t in SHORTCUTS)
        tell(self, "Keyboard shortcuts", "Keyboard shortcuts", f"<table cellpadding=3>{rows}</table>")

    def _may_discard(self) -> bool:
        if not self._dirty or not self.document or not self.document.used_layers():
            return True
        box = QMessageBox(QMessageBox.Icon.Question, "Save your work?", "Your paint and settings are not saved.\n"
                          "Finished previews are kept either way.",
                          QMessageBox.StandardButton.NoButton, self)
        save = box.addButton("Save", QMessageBox.ButtonRole.AcceptRole)
        drop = box.addButton("Don't save", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return self.save_project() if box.clickedButton() is save else box.clickedButton() is drop

    # -- playback
    def _shown(self, shown: Shown) -> None:
        self.player.drawn()
        if self.playing:
            self.position = shown.index
        self.viewport.set_shown(shown)
        self._show_position()

    def _show_position(self) -> None:
        if self.index:
            self.timeline.set_position(self.position)
            self.time.setText(f"{clock(self.index.time(self.position))} / {clock(self.index.duration)}   "
                              f"Frame {self.position + 1} of {len(self.index)}")

    def seek(self, i: int) -> None:
        self._stop_playing()
        self.position = min(max(i, 0), len(self.index) - 1)
        self.player.show_frame(self.position)
        self._show_position()

    def step(self, n: int) -> None:
        self.seek(self.position + n)

    def _play_from(self, i: int) -> None:
        self.playing = True
        self.play_button.setIcon(theme.icon("pause"))
        start, stop, loop = i, len(self.index), False
        inside = next((r for r in reversed(self.previews) if r[0] <= i < r[1]), None)
        if inside and inside[1] - inside[0] < len(self.index):
            start, stop, loop = *inside, True  # Repeat a preview, so flicker is easy to judge.
        self.player.play(start, stop, self.speed.currentData(), loop)

    def toggle_play(self) -> None:
        if self.playing:
            self.seek(self.position)
        else:
            self._play_from(0 if self.position >= len(self.index) - 1 else self.position)

    def _jump(self, way: int) -> None:
        """To the previous or next preview."""
        starts = sorted({a for a, _ in self.previews})
        there = [a for a in starts if a > self.position] if way > 0 else [a for a in reversed(starts)
                                                                           if a < self.position]
        if there:
            self.seek(there[0])
        else:
            self._status("There is no other preview in that direction.")

    def _stop_playing(self) -> None:
        self._play_after = 0
        self.playing = False
        self.play_button.setIcon(theme.icon("play"))

    def _stopped(self) -> None:
        if self.playing:
            self._stop_playing()
            self.position = len(self.index) - 1
            self._show_position()

    # -- masks
    def _checkpoint(self) -> None:
        self.document.checkpoint()

    def _document_changed(self, *, repaint: bool = True, dirty: bool = True) -> None:
        self._dirty = self._dirty or dirty
        self._report = ""
        if repaint:
            self.viewport.refresh_mask()
        self._show_area_details()
        self._check_results()
        self._enable()

    def _show_area_details(self) -> None:
        layer = self.document.layer
        self.panel.show_document(self.document, self.index)
        self.panel.show_settings(self.document)
        self.timeline.set_range(layer.start, layer.stop)
        self.timeline.editable = not layer.locked
        self.viewport.set_locked(layer.locked)
        self._show_states()

    def _painted_on(self) -> None:
        self._status("")
        self._document_changed(repaint=False)

    def _locked(self) -> bool:
        layer = self.document.layer
        if layer.locked:
            self._status(f"“{layer.name}” is locked. Unlock it to change it.")
        return layer.locked

    def undo(self, redo: bool = False) -> None:
        if blocked := self.document.blocked_by(redo):
            self._status(f"That would change “{blocked.name}”, which is locked. Unlock it first.")
        elif self.document.redo() if redo else self.document.undo():
            self._document_changed()

    def redo(self) -> None:
        self.undo(redo=True)

    def _select_area(self, i: int) -> None:
        self.document.current = i
        self.viewport.refresh_mask()
        self._show_area_details()
        self._show_coverage()
        self._enable()

    def _toggle_area(self, i: int, on: bool) -> None:
        self.document.checkpoint()
        self.document.layers[i].enabled = on
        self._document_changed()

    def _show_area(self, i: int, on: bool) -> None:
        self.document.layers[i].visible = on
        self._document_changed()

    def _lock_area(self, i: int, on: bool) -> None:
        """A lock also fixes the settings, so that changing the project's defaults cannot reach a finished area."""
        layer = self.document.layers[i]
        if on and layer.settings is None:
            layer.settings = self.document.defaults
        layer.locked = on
        self._document_changed()
        self._status(f"“{layer.name}” is locked: its paint, times, settings and results stay as they are."
                     if on else "")

    def _rename_area(self, i: int, name: str) -> None:
        if name and name != self.document.layers[i].name:
            self.document.layers[i].name = name
            self._document_changed(repaint=False)

    def _area_action(self, name: str) -> None:
        getattr(self.document, name)()
        self._document_changed()

    def _delete_area(self) -> None:
        if not self._locked():
            self.document.remove_layer(self.document.current)
            self._document_changed()

    def _clear(self) -> None:
        if not self.document.layer.is_empty() and not self._locked():
            self.document.clear()
            self._document_changed()

    def _set_range(self, start: int, stop: int, record: bool = False) -> None:
        if self._locked():
            return
        if record:
            self.document.checkpoint()
        self.document.set_range(start, stop)
        self._document_changed(repaint=False)

    def _starts_here(self) -> None:
        stop = self.document.layer.stop
        self._set_range(self.position, stop if stop > self.position else len(self.index), record=True)

    def _ends_here(self) -> None:
        start = self.document.layer.start
        self._set_range(start if start <= self.position else 0, self.position + 1, record=True)

    def _escape(self) -> None:
        if not self.viewport.cancel_polygon() and self.job:
            self.cancel()

    # -- view options
    def _brush_from_viewport(self, size: int) -> None:
        self.brush.blockSignals(True)
        self.brush.setValue(size)
        self.brush.blockSignals(False)

    def _mask_visible(self, on: bool) -> None:
        self.viewport.mask_visible = on
        self.viewport.update()

    def _opacity(self, value: int) -> None:
        self.viewport.mask_opacity = value / 100
        self.viewport.update()

    def _compare(self) -> None:
        self.viewport.set_mode(self.compare.currentData())

    # -- settings
    def _settings_changed(self) -> None:
        doc, layer, now = self.document, self.document.layer, self.panel.settings()
        if self._locked() or now == doc.settings_of(layer):
            return
        doc.checkpoint()
        kept = []
        if layer.settings is not None:
            layer.settings = now
        else:
            # The defaults change for this area and for new ones. Areas with finished results keep what they had:
            # adjusting the second watermark must not undo the first.
            for other in doc.layers:
                state = self.found.areas.get(other.id)
                if other is not layer and other.settings is None and state and state.done:
                    other.settings = doc.defaults
                    kept.append(f"“{other.name}”")
            doc.defaults = now
            self.settings.setValue("backend", now.backend)
        self._document_changed(repaint=False)
        self._status(f"{' and '.join(kept)} {'keeps its' if len(kept) == 1 else 'keep their'} settings, because "
                     "finished results use them." if kept else "")

    def _own_settings(self, on: bool) -> None:
        self.document.checkpoint()
        self.document.layer.settings = self.document.defaults if on else None
        self._document_changed(repaint=False)

    def _share_settings(self) -> None:
        doc = self.document
        now = doc.settings_of(doc.layer)
        doc.checkpoint()
        doc.defaults = now
        for layer in doc.layers:
            if not layer.locked:
                layer.settings = None
        self._document_changed(repaint=False)

    def _limits_changed(self) -> None:
        """Where and with how much memory to work. Finished results stay valid."""
        self.limits = self.panel.limits()
        self._dirty = True

    # -- results
    def _check_results(self) -> None:
        """Look up what is finished for the project as it is now. The answer arrives at ``_found``."""
        if self.info:
            self.results.ask(self._project(), self.session.file if self._dirty else None)

    def _found(self, found: Found) -> None:
        if not self.info or (found.overall is not None and len(found.overall) != len(self.index)):
            return
        if found.error and found.error != self.found.error:
            self._problem("Results are not available", found.error)
        self.found = found
        self.player.set_compositor(found.compositor)
        self._show_states()
        self._show_coverage()
        if self._play_after and found.number >= self._play_after:
            self._play_after = 0
            self._play_from(self.position)
        elif not self.playing:
            self.player.show_frame(self.position)

    def _damaged(self, path: str) -> None:
        self._status("Part of a finished result is damaged. Preview again to repair it; the rest is kept.")
        self._check_results()

    def _where(self, spans: list[tuple[int, int]]) -> str:
        t = self.index.time
        shown = [f"{clock(t(a)).split('.')[0]}–{clock(t(b)).split('.')[0]}" if b - a > 1 else f"frame {a + 1}"
                 for a, b in spans[:6]]
        return ", ".join(shown) + (f" and {len(spans) - 6} more" if len(spans) > 6 else "")

    def _state(self, layer) -> tuple[str, str]:
        """An area's state and an explanation in words."""
        state = self.found.areas.get(layer.id)
        if layer.is_empty():
            return "empty", f"{layer.name}\nNothing is painted in this area yet."
        lines = [layer.name]
        if state:
            seconds = self.index.time
            whole = seconds(layer.stop) - seconds(layer.start)
            done = whole * state.done / max(1, state.needed)
            if state.done:
                lines.append(f"Finished: {self._where(runs_of(state.ready))} ({done:.1f} of {whole:.1f} s)")
            changed = state.changed if not state.done else ""  # An earlier version that is still here counts as done.
            if changed:
                lines.append(f"Not finished, because {changed} since its last preview. Undo brings it back.")
            for name in state.blocked:
                lines.append(f"“{name}” now touches it, so where both are active the two have to be made again "
                             "together. Lock this area to keep it as it is.")
            if state.damaged:
                lines.append(f"Damaged files: {self._where(state.damaged)}. Preview again to repair.")
        if layer.settings is not None:
            lines.append("Has its own settings.")
        if layer.locked:
            lines.append("Locked.")
        if not layer.enabled:
            kind = "off"
            lines.append("Switched off: left alone in previews and exports.")
        elif layer.id in self.active_job.get("working", ()):
            kind = "busy"
        elif layer.id in self.active_job.get("failed", ()):
            kind = "error"
            lines.append("The last attempt failed. Preview again to continue.")
        elif state is None:
            kind = "none"
        elif state.damaged:
            kind = "damaged"
        elif state.done == state.needed:
            kind = "done"
        elif (state.changed and not state.done) or state.blocked:
            kind = "changed"
        else:
            kind = "part" if state.done else "none"
        return kind, "\n".join(lines)

    def _show_states(self) -> None:
        if not self.document or self.panel.areas.count() != len(self.document.layers):
            return
        for n, layer in enumerate(self.document.layers):
            kind, text = self._state(layer)
            self.panel.row(n).show_state(kind, text)
            if n == self.document.current:
                self.panel.about.setText("\n".join(text.split("\n")[1:]) or "Not rendered yet.")
        self.panel.status.setText(self._advice())

    def _advice(self) -> str:
        """What the results on screen leave out."""
        if self.job:
            return self.active_job.get("note", "")
        if self._report:
            return self._report
        r = self.preview
        if not r or not self.found.areas:
            return ""
        names = [f"“{n}”" for n in self.found.missing(*r)]
        if not names:
            return ""
        have = self.found.overall[r[0] : r[1]].max(initial=0) > 1
        text = f"{' and '.join(names)} {'is' if len(names) == 1 else 'are'} not finished in the last preview."
        return text + (" Preview again to add the missing part; the rest is kept." if have else
                       " Preview again to see the new result.")

    def _show_coverage(self) -> None:
        if self.index is None:
            return
        one = self.coverage_of.currentData() == "one"
        layer = self.document.layer
        bars = self.found.by_area.get(layer.id, []) if one else self.found.coverage
        marks = [(a, b, FAILED) for a, b in self.trouble]
        for state in self.found.areas.values():
            if state.damaged and (state.id == layer.id or not one):
                marks += [(a, b, FAILED) for a, b in state.damaged]
        marks += [(a, b, BUSY) for area, (a, b) in self.active_job.get("busy", {}).items()
                  if not one or area == layer.id]
        self.timeline.set_coverage(bars, marks, self.previews)

    def _describe_frame(self, i: int) -> str:
        out = []
        for layer in self.document.layers:
            state = self.found.areas.get(layer.id)
            if layer.enabled and state and layer.start <= i < layer.stop:
                out.append(f"{'✓' if state.ready[i] else '○'} {layer.name}: "
                           f"{'finished' if state.ready[i] else 'not rendered'}")
        return "\n".join(out)

    # -- jobs
    def _busy(self) -> bool:
        if self.job:
            self._status("One job at a time: wait for this one, or cancel it.")
        return bool(self.job)

    def _painted(self) -> bool:
        """Explain what is missing instead of doing nothing."""
        if self.document.used_layers():
            return True
        tell(self, "Nothing painted yet", "First show CleanFrame what to remove.",
             "Choose the brush, then paint over the unwanted text or object on the picture. Cover all of it, "
             "including outlines and shadows.")
        return False

    def _model_ready(self) -> bool:
        for layer in self.document.used_layers():
            engine = self.document.settings_of(layer).backend
            model = BACKENDS[engine].model_id
            if model and not self._usable(engine):
                self.show_models(model)
                if not self._usable(engine):
                    return False
        return True

    def _clip(self) -> tuple[int, int]:
        """The range a clip preview covers: around the playhead, at its full length even near either end."""
        half = self.panel.length.value() / 2
        layers = self.document.used_layers()
        low, high = (self.index.time(f) for f in (min(x.start for x in layers), max(x.stop for x in layers)))
        middle = min(max(self.index.time(self.position), low + half), max(low + half, high - half))
        return self.index.at_time(max(0.0, middle - half)), self.index.at_time(middle + half) + 1

    def _here(self) -> tuple[int, int] | None:
        """The preview under the playhead."""
        return next((r for r in reversed(self.previews) if r[0] <= self.position < r[1]), None)

    def preview_clip(self, areas: list[str] | None = None, force: bool = False) -> None:
        if self._busy() or not self._painted() or not self._model_ready():
            return
        again, clip = self._here(), self._clip()
        # Inside an earlier preview of this length, stay with it: the point is usually to see it with a change.
        if again and abs((again[1] - again[0]) - (clip[1] - clip[0])) <= 2:
            clip = again
        self._start_preview([clip], areas, force)

    def preview_everywhere(self) -> None:
        if self._busy() or not self._painted() or not self._model_ready():
            return
        if not self.previews:
            return self.preview_clip()
        self._start_preview(list(self.previews))

    def preview_frame(self) -> None:
        if not self._busy() and self._painted() and self._model_ready():
            self._start_preview([(self.position, self.position + 1)], quick=True)

    def _start_preview(self, ranges: list[tuple[int, int]], areas: list[str] | None = None, force: bool = False,
                       quick: bool = False) -> None:
        self._stop_playing()
        layers = [x for x in self.document.used_layers() if areas is None or x.id in areas]
        if not layers:
            return self._problem("Nothing to clean here", "This area is switched off or has no paint.\n\nSwitch it on "
                                                          "or paint something first.")
        low, high = min(x.start for x in layers), max(x.stop for x in layers)
        ranges = [(max(a, low), min(b, high)) for a, b in ranges if max(a, low) < min(b, high)]
        if not ranges:
            return self._problem("Nothing to clean here", "Nothing is marked for removal in this part of the video.\n\n"
                                                          "Move the playhead into the removal range, or change the "
                                                          "range.")
        path = Path(self._temp.name) / "preview.cleanframe"
        self._project()._write(path)

        def done(reply: dict) -> None:
            self._end_job()
            if not quick:
                for r in ranges:  # One that covers earlier ones takes their place.
                    self.previews = [p for p in self.previews if not (r[0] <= p[0] and p[1] <= r[1])] + [r]
                here = next((r for r in ranges if r[0] <= self.position < r[1]), ranges[0])
                self.preview, self.position, self._dirty = here, here[0], True
            self.trouble = []
            self._check_results()
            if not quick:  # Not before the new results are known, or the first frames would show the original.
                self._play_after = self.results.asked
            self._report = self._preview_report(reply, quick)
            self._show_states()

        self._begin("Preparing preview", ranges)
        self.engine.request("reconstruct", project=str(path), ranges=ranges, areas=areas, force=force, quick=quick,
                            done=done, failed=self._failed, progress=self._progress, cancelled=self._cancelled,
                            event=self._job_event)

    @staticmethod
    def _preview_report(reply: dict, quick: bool) -> str:
        s = reply["summary"]
        took = f"Done in {max(1, reply['seconds']):.0f} s{' on the processor' if reply['device'] == 'cpu' else ''}. "
        if quick:
            text = took + ("This is one frame only, and not kept for the export. Preview a clip to see how steady it "
                           "looks in motion.")
        elif not s["runs_rendered"]:
            text = f"{s['message']} It repeats so you can judge how steady it looks."
        else:
            text = took
            if s["frames_reused"]:
                text += f"{s['frames_reused']} finished frames were reused and {s['frames_rendered']} rendered. "
            text += "It repeats so you can judge how steady it looks. Press C to compare with the original."
        if s["scale"] < 1:
            text += (f" The area is large, so it was rebuilt at {s['scale']:.0%} resolution to fit in memory "
                     "and may look softer. If other programs were using the graphics card, close them, clear this "
                     "area's results and preview again.")
        return text

    def _job_event(self, message: dict) -> None:
        """News from the running job: what it reuses, and which frames it works on."""
        if not self.job:
            return
        if "note" in message:
            self.active_job["note"] = message["note"]
            self._show_states()
            return
        area = message["area"]
        if "busy" in message:
            self.active_job["busy"] = {area: tuple(message["busy"])}
            if self.active_job["working"] != {area}:
                self.active_job["working"] = {area}
                self._show_states()
            self._show_coverage()
        elif not self._refresh.isActive():  # Finished runs can be looked at while the rest is still being made.
            self._refresh.start()

    # -- clearing
    def clear(self, what: str, then=lambda: None) -> None:
        """Ask how much would be freed, get the user's agreement, then delete. ``what``: ``area``, ``area here``,
        ``here``, ``project``, ``unused``, ``temporary`` or ``old``."""
        if self._busy():
            return
        name = self.document.layer.name if self.document else ""
        here = self._here() if self.document else None
        if what.endswith("here") and not here:
            return self._status("Move the playhead into a preview first (Ctrl+Left or Ctrl+Right).")
        if self.document and what.startswith("area") and self._locked():
            return
        text = {"area": f"Delete all finished results of “{name}”, in the whole video and including earlier versions?",
                "area here": f"Delete the results of “{name}” in this preview?",
                "here": "Delete the results of all areas in this preview?",
                "project": "Delete all finished results of this project, including earlier versions?",
                "unused": "Delete results of earlier paint and settings? Undo will then have to render them again.",
                "temporary": "Delete temporary files? Finished results are not affected.",
                "old": "Delete the results that version 0.1 left behind?"}[what]
        if what in ("temporary", "old"):
            op, options = "clear_temporary", {"old": what == "old"}
        else:
            path = Path(self._temp.name) / "clear.cleanframe"
            self._project()._write(path)
            op, options = "clear", {"project": str(path), "unused": what == "unused"}
            if what.startswith("area"):
                options["areas"] = [self.document.layer.id]
            if what.endswith("here"):
                options["range"] = here

        def cleared(reply: dict) -> None:
            self._end_job()
            if what == "here":
                self.previews = [r for r in self.previews if r != here]
            elif what == "project":
                self.previews = []
            self.preview = self.preview if self.preview in self.previews else None
            self._report = ""
            self._check_results()
            self._status(f"Freed {size_text(reply['freed'])}.")
            then()

        def measured(reply: dict) -> None:
            self._end_job()
            kept = (f"Results that are also used elsewhere are kept: {', '.join(reply['kept'])}."
                    if reply.get("kept") else "")
            if not reply["freed"]:
                return self._status(f"There is nothing to clear. {kept}".strip())
            detail = (f"{text}\n\nThis frees about {size_text(reply['freed'])} and cannot be undone. What you still "
                      f"need would have to be rendered again.\n\n{kept}").strip()
            if what in ("temporary", "old"):
                detail = f"{text}\n\nThis frees about {size_text(reply['freed'])} and cannot be undone."
            if ask(self, "Clear results?", detail, "Delete"):
                self._begin("Clearing")
                self.engine.request(op, **options, done=cleared, failed=self._failed, cancelled=self._cancelled)

        self._begin("Checking")
        self.engine.request(op, **options, dry=True, done=measured, failed=self._failed, cancelled=self._cancelled)

    def show_storage(self) -> None:
        StorageDialog(self, self.project_id, self.info.fingerprint if self.info else "", lambda: self.found.recipes,
                      self.clear, self.engine, bool(self.job)).exec()
        self._check_results()

    def recover(self) -> None:
        if self._busy():
            return
        if not recoverable():
            return self._status("There is no unsaved work to recover.")
        dialog = RecoverDialog(self)
        if dialog.exec() and dialog.chosen:
            self.open(str(dialog.chosen.file))

    def export(self) -> None:
        if self._busy():
            return
        painted = bool(self.document.used_layers())
        if not painted and not self.info.subtitles:
            self._painted()
            return
        self._stop_playing()
        self._status("Checking which formats this computer can write…")
        self.export_button.setEnabled(False)

        def failed(message: str, hint: str) -> None:
            self._status("")
            self._failed(message, hint)

        self.engine.request("encoders", pix_fmt=planar_format(self.info.pix_fmt),
                            size=[self.info.width, self.info.height], failed=failed,
                            done=lambda r: self._export_dialog(r["encoders"], painted))

    def _export_dialog(self, encoders: list[str], painted: bool) -> None:
        self._status("")
        self._enable()
        dialog = ExportDialog(self, self.info, self.index, encoders, painted, self.settings.value("export_folder", ""))
        if not dialog.exec():
            return
        target, settings, clean = dialog.result_settings()
        if clean and not self._model_ready():
            return
        self.settings.setValue("export_folder", str(Path(target).parent))
        self.start_export(target, settings, clean)

    def start_export(self, target: str, settings, clean: bool = True) -> None:
        project = self._project()
        project.export = settings
        path = Path(self._temp.name) / "export.cleanframe"
        project._write(path)

        def done(reply: dict) -> None:
            self._end_job()
            self.trouble = []
            self._check_results()
            self._exported(reply)

        self._begin("Preparing export", [(0, len(self.index))])
        self.engine.request("export", project=str(path), target=target, clean=clean, done=done, failed=self._failed,
                            progress=self._progress, cancelled=self._cancelled, event=self._job_event)

    def _exported(self, reply: dict) -> None:
        detail = f"{reply['size'] / 1e6:,.1f} MB, {reply['frames']} frames, finished in {clock(reply['seconds'])}."
        summary = reply.get("summary") or {}
        if summary.get("frames_reused"):
            detail += (f"\n{summary['frames_reused']:,} repaired frames were already finished and "
                       f"{summary['frames_rendered']:,} were rendered.")
        if reply["notes"]:
            detail += "\n\n" + "\n".join(reply["notes"])
        box = QMessageBox(QMessageBox.Icon.Information, "Export finished", f"Saved “{Path(reply['path']).name}”.",
                          QMessageBox.StandardButton.Ok, self)
        box.setInformativeText(detail)
        show = box.addButton("Show in folder", QMessageBox.ButtonRole.ActionRole)
        box.exec()
        if box.clickedButton() is show:
            reveal(reply["path"])

    def _begin(self, text: str, ranges: list[tuple[int, int]] = ()) -> None:
        self.job, self.paused = text, False
        self.active_job = {"ranges": list(ranges), "busy": {}, "working": set(), "note": ""}
        self._stage = ("", 0.0)
        self.pause_button.setText("Pause")
        self.pause_button.setEnabled(True)
        self.cancel_button.setEnabled(True)
        self.progress_text.setText(text + "…")
        self.progress.setRange(0, 0)
        self.progress_bar.show()
        self._enable()

    def _end_job(self) -> None:
        self.job, self.active_job = "", {}
        self.results.bad.clear()  # The job repaired damaged files, and a repaired one can have the same name.
        self.progress_bar.hide()
        self._show_states()
        self._show_coverage()
        self._enable()

    def _progress(self, stage: str, fraction: float) -> None:
        if not self.job or self.paused:
            return
        now = time.monotonic()
        if stage != self._stage[0]:
            self._stage = (stage, now)
        self.progress.setRange(0, 1000 if fraction > 0 else 0)
        self.progress.setValue(int(fraction * 1000))
        text = f"{stage}… {fraction:.0%}" if fraction > 0 else f"{stage}…"
        elapsed = now - self._stage[1]
        if elapsed > 3 and 0.02 < fraction < 1:
            text += f"   about {clock(elapsed * (1 - fraction) / fraction).split('.')[0]} left"
        self.progress_text.setText(text)

    def toggle_pause(self) -> None:
        self.paused = not self.paused
        self.engine.control("pause" if self.paused else "resume")
        self.pause_button.setText("Resume" if self.paused else "Pause")
        if self.paused:
            self._paused_at = time.monotonic()
            self.progress_text.setText("Paused")
        else:  # Time spent paused must not count towards the estimate.
            self._stage = (self._stage[0], self._stage[1] + time.monotonic() - self._paused_at)

    def cancel(self) -> None:
        self.cancel_button.setEnabled(False)
        self.pause_button.setEnabled(False)
        self.paused = True  # Late progress messages must not replace this text.
        self.progress_text.setText("Stopping…")
        self.engine.control("cancel")

    def _cancelled(self) -> None:
        self._end_job()
        self._check_results()
        self._status("Stopped. Finished work was kept, so starting again continues from there.")

    def _failed(self, message: str, hint: str) -> None:
        failed, spans = set(self.active_job.get("working", ())), list(self.active_job.get("busy", {}).values())
        self._end_job()
        self.active_job, self.trouble = {"failed": failed}, spans
        self._check_results()
        tell(self, "That did not work", message, hint, QMessageBox.Icon.Warning)

    # -- state
    def _enable(self) -> None:
        free = not self.job
        self.open_button.setEnabled(free)
        self.models_button.setEnabled(free)
        self.export_button.setEnabled(free)
        for w in (self.panel.clip, self.panel.clip_more, self.panel.frame):
            w.setEnabled(free)
        anytime = ("Rename", "Duplicate", "Use its settings for all areas", "Delete area")
        for text, action in self.menu_actions.items():
            action.setEnabled(free or text in anytime)
        self.undo_button.setEnabled(bool(self.document) and self.document.can_undo())
        self.redo_button.setEnabled(bool(self.document) and self.document.can_redo())
        model = BACKENDS[self.panel.preset.currentData()].model_id
        self.panel.missing.setVisible(bool(model) and not (installed(model) and runtimes.ready()))

    @staticmethod
    def _usable(backend: str) -> bool:
        """Whether everything an engine needs is installed."""
        model = BACKENDS[backend].model_id
        return not model or (installed(model) and runtimes.ready())

    def show_models(self, focus: str = "") -> None:
        if focus and runtimes.managed() and not runtimes.ready():  # Not just a model is missing.
            return self.show_setup()
        model = focus or BACKENDS[self.panel.preset.currentData()].model_id or ""
        ComponentsDialog(self, self.engine, model, busy=bool(self.job)).exec()
        self._components_changed()

    def show_setup(self) -> None:
        if self.job:
            return self._status("Wait for the current job to finish, or cancel it, before setting up CleanFrame.")
        dialog = setup.SetupDialog(self, self.engine, self.settings)
        dialog.exec()
        if dialog.restart_needed:
            tell(self, "Start CleanFrame again", "CleanFrame closes now.",
                 "When you start it again, it uses the shared components, results and settings.")
            return self.close() and None
        self._components_changed()

    def _components_changed(self) -> None:
        self._enable()
        self.setup_button.setVisible(runtimes.managed() and not runtimes.ready())

    def show_about(self) -> None:
        AboutDialog(self, self.engine, self.show_updates).exec()

    def show_updates(self, releases: list | None = None) -> None:
        UpdateDialog(self, self.settings, releases).exec()

    def _look_for_updates(self) -> None:
        """Quietly: a failure is not worth a message."""
        def found(releases: list) -> None:
            self._releases = releases
            if new := updates.newer(releases, betas=use_betas(self.settings)):
                self.update_button.setText(f"CleanFrame {new.version} is available")
                self.update_button.show()
                self._status(f"CleanFrame {new.version} is available. See More, Check for updates.")

        self._update_check = Check()
        self._update_check.found.connect(found)
        self._update_check.start()

    def _show_hardware(self, hardware: dict) -> None:
        tip = "\n".join(f"{k}: {v}" for k, v in hardware.items())
        if hardware.get("problem"):
            text = "The AI engine does not work. Open AI components to check or repair it."
        elif hardware.get("gpu"):
            text = f"{hardware['gpu']} ready"
        elif hardware.get("torch"):
            text = "AI runs on the processor, slowly." if runtimes.managed() else \
                "No supported graphics card found. AI will run on the processor, slowly."
        else:
            text = "No AI engine is installed, so only the Fast setting works."
        self._chip(text, tip)

    def _engine_broken(self, detail: str) -> None:
        self._chip("The processing engine does not start. Open AI components to check or repair it.", detail)

    def _chip(self, text: str, tip: str) -> None:
        self.hardware.setText(text)
        self.hardware.setToolTip(tip)
        self.chip.setText(text)
        self.chip.setToolTip(tip)
        self._components_changed()

    def _status(self, text: str) -> None:
        self.status.setText(text)
        self.status.setToolTip(text)

    def _problem(self, title: str, text: str) -> None:
        head, _, rest = text.partition("\n\n")
        tell(self, title, head, rest, QMessageBox.Icon.Warning)

    def closeEvent(self, event) -> None:
        if self.job and not ask(self, "Stop and close?", "CleanFrame is still working. Finished work is kept.",
                                "Stop and close", "Keep working"):
            return event.ignore()
        if not self._may_discard():
            return event.ignore()
        self.results.close()  # Finishes a recovery copy that is being written.
        self.player.close()
        self.engine.close()
        if self._update_check:
            self._update_check.wait(16000)
        if self.session:
            self.session.close()
        self._temp.cleanup()
        event.accept()
