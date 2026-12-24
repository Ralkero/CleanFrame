"""The main window's behaviour: ties the picture, timeline, panel and inference process together."""

from __future__ import annotations

import copy
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import QSettings, QThread, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QFileDialog, QMessageBox

from .. import paths
from ..backends.registry import BACKENDS
from ..errors import CleanFrameError
from ..masks import MaskDocument, RefineSettings
from ..media import FrameIndex, MediaInfo, planar_format, probe
from ..models import installed
from ..pipeline.composite import Compositor
from ..pipeline.plan import MaskTimeline
from ..pipeline.reconstruct import store_for, work_range
from ..pipeline.store import ResultStore
from ..project import ProcessSettings, Project
from . import theme
from .chrome import TOOLS, Chrome
from .dialogs import ExportDialog, ModelsDialog, ask, reveal, tell
from .engine import Engine
from .player import Player, Shown
from .timeline import clock

VIDEO_FILTER = ("Videos and projects (*.cleanframe *.mp4 *.mkv *.mov *.avi *.webm *.m4v *.ts *.m2ts *.mpg *.mpeg "
                "*.wmv *.flv);;All files (*)")
PROJECT_FILTER = "CleanFrame project (*.cleanframe)"


SHORTCUTS = (
    ("Ctrl+O, Ctrl+S, Ctrl+E", "Open, save project, export"),
    ("Space", "Play or pause"), ("← →", "One frame back or forward (Shift: one second)"),
    ("Home, End", "First, last frame"),
    *((key, text) for _, text, key in TOOLS), ("[ ]", "Smaller, larger brush (or Shift + mouse wheel)"),
    ("Ctrl+Z, Ctrl+Shift+Z", "Undo, redo"), ("Delete", "Clear this area's paint"),
    ("I, O", "Removal starts here, ends here"), ("P", "Preview a clip"), ("C", "Cleaned, original, compare"),
    ("M", "Show or hide paint"), ("F, 1", "Fit to window, full size"), ("Mouse wheel", "Zoom"),
    ("Esc", "Cancel"),
)


class Loader(QThread):
    """Reads a video's details without blocking the window."""

    loaded = Signal(object, object, object)
    failed = Signal(str)

    def __init__(self, path: str) -> None:
        super().__init__()
        self.path = path

    def run(self) -> None:
        try:
            project, path = None, self.path
            if path.lower().endswith(".cleanframe"):
                project = Project.load(Path(path))
                path = project.source["path"]
            info, index = probe(path)
            if project and (project.source["size"] != info.size_bytes or project.document.n_frames != len(index)):
                raise CleanFrameError("The video this project was made with has changed.",
                                      f"Restore the original file at:\n{path}")
            self.loaded.emit(info, index, project)
        except CleanFrameError as exc:
            self.failed.emit(exc.full_text())
        except Exception as exc:
            self.failed.emit(f"This file could not be opened.\n\nDetails: {type(exc).__name__}: {exc}")


class Window(Chrome):
    def __init__(self) -> None:
        super().__init__()
        self.settings = QSettings(str(paths.home() / "settings.ini"), QSettings.Format.IniFormat)
        self.info: MediaInfo | None = None
        self.index: FrameIndex | None = None
        self.document: MaskDocument | None = None
        self.position = 0
        self.playing = False
        self.preview: tuple[int, int] | None = None  # The frames the current results were made for.
        self.preview_store = ""
        self.job = ""
        self.paused = False
        self._paused_at = 0.0
        self._stage = ("", 0.0)
        self._loader: Loader | None = None
        self._project_path: Path | None = None
        self._dirty = False
        self._temp = tempfile.TemporaryDirectory(prefix="cleanframe-", ignore_cleanup_errors=True)
        self.engine = Engine()
        self.player = Player()
        self._connect()
        self._shortcuts()
        self._enable()

    def _connect(self) -> None:
        self.engine.ready.connect(self._show_hardware)
        self.player.shown.connect(self._shown)
        self.player.failed.connect(lambda text: self._problem("Playback problem", text))
        self.player.stopped.connect(self._stopped)

        self.open_big.clicked.connect(self.choose_video)
        self.open_button.clicked.connect(self.choose_video)
        self.save_button.clicked.connect(lambda: self.save_project())
        self.models_button.clicked.connect(lambda: self.show_models())
        self.export_button.clicked.connect(self.export)
        self.undo_button.clicked.connect(self.undo)
        self.redo_button.clicked.connect(self.redo)
        self.pause_button.clicked.connect(self.toggle_pause)
        self.cancel_button.clicked.connect(self.cancel)

        for text, action in (("Save paint as a picture…", self.export_mask),
                             ("Use a picture as paint…", self.import_mask),
                             ("Keyboard shortcuts", self.show_shortcuts),
                             ("Open the logs folder", lambda: reveal(str(paths.logs_dir() / "app.log")))):
            self.more_menu.addAction(text, action)

        v = self.viewport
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
        p.area_renamed.connect(self._rename_area)
        p.add_area.connect(lambda: self._area_action("add_layer"))
        p.copy_area.connect(lambda: self._area_action("duplicate_layer"))
        p.delete_area.connect(self._delete_area)
        p.clear_area.connect(self._clear)
        p.set_start.connect(self._starts_here)
        p.set_stop.connect(self._ends_here)
        p.whole_video.connect(lambda: self._set_range(0, len(self.index), record=True))
        p.settings_changed.connect(self._settings_changed)
        p.preview_clip.connect(self.preview_clip)
        p.preview_frame.connect(self.preview_frame)
        p.open_models.connect(lambda: self.show_models())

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
        on("P", self.preview_clip)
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

    def open(self, path: str) -> None:
        if self._loader or self.job or not self._may_discard():
            return
        self._stop_playing()
        self.settings.setValue("folder", str(Path(path).parent))
        self.pages.setCurrentIndex(0)
        self.hero.setText(f"Opening {Path(path).name}")
        self.open_big.setEnabled(False)
        self.loading.show()
        self._loader = Loader(path)
        self._loader.loaded.connect(self._loaded)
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

    def _loaded(self, info: MediaInfo, index: FrameIndex, project: Project | None) -> None:
        path = self._end_loading()
        self._project_path = Path(path) if project else None
        self.info, self.index = info, index
        self.document = project.document if project else MaskDocument(info.width, info.height, len(index))
        self.player.set_compositor(None)
        self.preview, self.preview_store = None, ""
        self.viewport.open(info, self.document)
        self.viewport.set_brush(max(8, info.height // 18))
        self.timeline.open(index)
        if project:
            self.panel.show_settings(project.process, project.refine)
        else:
            self.panel.show_settings(ProcessSettings(backend=self._default_backend()),
                                     RefineSettings.for_height(info.height))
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
        self._document_changed(dirty=False)
        self._dirty = False
        self._status("Move to a frame where the unwanted thing is visible, then paint over it.")
        self.viewport.setFocus()

    def _default_backend(self) -> str:
        """The last choice if it can run, else the best installed engine."""
        for backend in (self.settings.value("backend", ""), "propainter", "sttn", "lama"):
            if backend in BACKENDS and (not BACKENDS[backend].model_id or installed(BACKENDS[backend].model_id)):
                return backend
        return "lama"

    # -- project
    def _project(self) -> Project:
        process, refine = self.panel.settings()
        return Project(self.info.identity(), (self.info.width, self.info.height), self.document, refine, process)

    def save_project(self) -> bool:
        path = self._project_path
        if path is None:
            name, _ = QFileDialog.getSaveFileName(self, "Save project",
                                                  str(Path(self.info.path).with_suffix(".cleanframe")), PROJECT_FILTER)
            if not name:
                return False
            path = Path(name)
        try:
            self._project().save(path)
        except OSError as exc:
            self._problem("Not saved", f"The project could not be saved.\n\n{exc}")
            return False
        self._project_path, self._dirty = path, False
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
        if self._busy():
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
        box = QMessageBox(QMessageBox.Icon.Question, "Save your work?", "Your paint and settings are not saved.",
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
        if self.preview and self._result_valid():
            a, b = self.preview
            if a <= i < b and b - a < len(self.index):
                start, stop, loop = a, b, True  # Repeat a preview, so flicker is easy to judge.
        self.player.play(start, stop, self.speed.currentData(), loop)

    def toggle_play(self) -> None:
        if self.playing:
            self.seek(self.position)
        else:
            self._play_from(0 if self.position >= len(self.index) - 1 else self.position)

    def _stop_playing(self) -> None:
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
        if repaint:
            self.viewport.refresh_mask()
        self.panel.show_document(self.document, self.index)
        self.timeline.set_range(self.document.layer.start, self.document.layer.stop)
        self._check_results()
        self._enable()

    def _painted_on(self) -> None:
        self._status("")
        self._document_changed(repaint=False)

    def undo(self) -> None:
        if not self.job and self.document.undo():
            self._document_changed()

    def redo(self) -> None:
        if not self.job and self.document.redo():
            self._document_changed()

    def _select_area(self, i: int) -> None:
        self.document.current = i
        self.viewport.refresh_mask()
        self.timeline.set_range(self.document.layer.start, self.document.layer.stop)
        self.panel.show_range(self.document, self.index)

    def _toggle_area(self, i: int, on: bool) -> None:
        if self.document.layers[i].enabled != on:
            self.document.checkpoint()
            self.document.layers[i].enabled = on
            self._dirty = True
            self.viewport.refresh_mask()
            self._check_results()
            self._enable()

    def _rename_area(self, i: int, name: str) -> None:
        if name and name != self.document.layers[i].name:
            self.document.layers[i].name = name
            self._dirty = True

    def _area_action(self, name: str) -> None:
        getattr(self.document, name)()
        self._document_changed()

    def _delete_area(self) -> None:
        self.document.remove_layer(self.document.current)
        self._document_changed()

    def _clear(self) -> None:
        if not self.job and not self.document.layer.is_empty():
            self.document.clear()
            self._document_changed()

    def _set_range(self, start: int, stop: int, record: bool = False) -> None:
        if record:
            self.document.checkpoint()
        self.document.set_range(start, stop)
        self._dirty = True
        self.timeline.set_range(self.document.layer.start, self.document.layer.stop)
        self.panel.show_range(self.document, self.index)
        self._check_results()
        self._enable()

    def _starts_here(self) -> None:
        if not self.job:
            stop = self.document.layer.stop
            self._set_range(self.position, stop if stop > self.position else len(self.index), record=True)

    def _ends_here(self) -> None:
        if not self.job:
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
        self.viewport.mode = self.compare.currentData()
        self.viewport.update()

    # -- results
    def _settings_changed(self) -> None:
        self._dirty = True
        self.settings.setValue("backend", self.panel.preset.currentData())
        self._check_results()
        self._enable()

    def _result_valid(self) -> bool:
        """Do the results on hand still match the paint and settings?"""
        if not self.preview or not self.document.used_layers():
            return False
        project = self._project()
        try:
            return str(store_for(project, *work_range(project, *self.preview)).folder) == self.preview_store
        except CleanFrameError:
            return False

    def _check_results(self) -> None:
        """Show results only while they are true. Undoing a change brings them back."""
        compositor = None
        if self._result_valid():
            document = MaskDocument(self.document.width, self.document.height, self.document.n_frames)
            document.layers = copy.deepcopy(self.document.used_layers())  # Painting must not alter what is shown.
            timeline = MaskTimeline(document, self.panel.settings()[1])
            compositor = Compositor(timeline, ResultStore(Path(self.preview_store)))
        changed = "Something changed since the last preview. Preview again to see the new result."
        self.panel.status.setText(changed if self.preview and not compositor else "")
        self.timeline.set_ready(self.preview if compositor else None)
        self.player.set_compositor(compositor)
        if self.index and not self.playing:
            self.player.show_frame(self.position)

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
        model = BACKENDS[self.panel.preset.currentData()].model_id
        if model and not installed(model):
            self.show_models(model)
            return installed(model)
        return True

    def preview_clip(self) -> None:
        if self._busy() or not self._painted() or not self._model_ready():
            return
        half = self.panel.length.value() / 2
        layers = self.document.used_layers()
        low, high = (self.index.time(f) for f in (min(x.start for x in layers), max(x.stop for x in layers)))
        # Keep the clip its full length when the playhead is near either end of the range.
        middle = min(max(self.index.time(self.position), low + half), max(low + half, high - half))
        start, stop = self.index.at_time(max(0.0, middle - half)), self.index.at_time(middle + half) + 1
        self._start_preview(start, stop, moving=True)

    def preview_frame(self) -> None:
        if not self._busy() and self._painted() and self._model_ready():
            self._start_preview(self.position, self.position + 1, moving=False)

    def _start_preview(self, start: int, stop: int, moving: bool) -> None:
        self._stop_playing()
        project = self._project()
        try:
            a, b = work_range(project, start, stop)
        except CleanFrameError as exc:
            return self._problem("Nothing to clean here", exc.full_text())
        path = Path(self._temp.name) / "preview.cleanframe"
        project.save(path)

        def done(reply: dict) -> None:
            self._end_job()
            self.preview, self.preview_store = (a, b), reply["store"]
            self.position = a if moving else min(max(self.position, a), b - 1)
            self._check_results()
            self.panel.status.setText(self._preview_report(reply, moving))
            if moving:
                self._play_from(a)

        self._begin("Preparing preview")
        self.engine.request("reconstruct", project=str(path), start=start, stop=stop, done=done, failed=self._failed,
                            progress=self._progress, cancelled=self._cancelled)

    @staticmethod
    def _preview_report(reply: dict, moving: bool) -> str:
        text = f"Done in {max(1, reply['seconds']):.0f} s{'' if reply['device'] == 'cuda' else ' on the processor'}. "
        if moving:
            text += "It repeats so you can judge how steady it looks. Press C to compare with the original."
        else:
            text += "This is one frame only. Preview a clip to see how steady it looks in motion."
        if reply["scale"] < 1:
            text += (f" The area is large, so it was rebuilt at {reply['scale']:.0%} resolution to fit in memory "
                     "and may look softer.")
        return text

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
        project.save(path)

        def done(reply: dict) -> None:
            self._end_job()
            if clean:
                self.preview, self.preview_store = (0, len(self.index)), reply["store"]
                self._check_results()
            self._exported(reply)

        self._begin("Preparing export")
        self.engine.request("export", project=str(path), target=target, clean=clean, done=done, failed=self._failed,
                            progress=self._progress, cancelled=self._cancelled)

    def _exported(self, reply: dict) -> None:
        detail = f"{reply['size'] / 1e6:,.1f} MB, {reply['frames']} frames, finished in {clock(reply['seconds'])}."
        if reply["notes"]:
            detail += "\n\n" + "\n".join(reply["notes"])
        box = QMessageBox(QMessageBox.Icon.Information, "Export finished", f"Saved “{Path(reply['path']).name}”.",
                          QMessageBox.StandardButton.Ok, self)
        box.setInformativeText(detail)
        show = box.addButton("Show in folder", QMessageBox.ButtonRole.ActionRole)
        box.exec()
        if box.clickedButton() is show:
            reveal(reply["path"])

    def _begin(self, text: str) -> None:
        self.job, self.paused = text, False
        self._stage = ("", 0.0)
        self.pause_button.setText("Pause")
        self.pause_button.setEnabled(True)
        self.cancel_button.setEnabled(True)
        self.progress_text.setText(text + "…")
        self.progress.setRange(0, 0)
        self.progress_bar.show()
        self._enable()

    def _end_job(self) -> None:
        self.job = ""
        self.progress_bar.hide()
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
        self._status("Stopped. Finished work was kept, so starting again continues from there.")

    def _failed(self, message: str, hint: str) -> None:
        self._end_job()
        tell(self, "That did not work", message, hint, QMessageBox.Icon.Warning)

    # -- state
    def _enable(self) -> None:
        free = not self.job
        self.viewport.set_locked(not free)
        self.timeline.editable = free
        self.panel.widget().setEnabled(free)
        self.open_button.setEnabled(free)
        self.models_button.setEnabled(free)
        self.more_button.setEnabled(free)
        self.export_button.setEnabled(free)
        self.undo_button.setEnabled(free and bool(self.document) and self.document.can_undo())
        self.redo_button.setEnabled(free and bool(self.document) and self.document.can_redo())
        model = BACKENDS[self.panel.preset.currentData()].model_id
        self.panel.missing.setVisible(bool(model) and not installed(model))

    def show_models(self, focus: str = "") -> None:
        ModelsDialog(self, self.engine, focus or BACKENDS[self.panel.preset.currentData()].model_id or "").exec()
        self._enable()

    def _show_hardware(self, hardware: dict) -> None:
        if hardware.get("gpu"):
            text = f"{hardware['gpu']} ready"
        elif hardware.get("torch"):
            text = "No supported graphics card found. AI will run on the processor, slowly."
        else:
            text = "PyTorch is not installed, so only the Fast setting works."
        self.hardware.setText(text)
        self.chip.setText(text)
        self.chip.setToolTip("\n".join(f"{k}: {v}" for k, v in hardware.items()))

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
        self.player.close()
        self.engine.close()
        self._temp.cleanup()
        event.accept()
