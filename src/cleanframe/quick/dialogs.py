"""Dialogs that both windows share, shown over the new one, and questions to the user."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

import numpy as np
from PySide6.QtCore import QRect, Qt
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox

from ..backends.registry import BACKENDS
from ..components import runtimes
from ..desk import borrow
from ..desk.opening import PICTURE_FILTER, PROJECT_FILTER, VIDEO_FILTER
from ..desk.session import recoverable
from ..errors import CleanFrameError
from ..media import planar_format

PNG = "PNG picture (*.png)"


class Dialogs:
    def __init__(self, studio) -> None:
        self.s = studio
        self.window = None  # The QQuickWindow.

    # -- showing them
    def run(self, dialog: QDialog) -> int:
        """In front of the window and centred on it, although it is no widget."""
        dialog.setWindowModality(Qt.WindowModality.ApplicationModal)
        dialog.winId()
        if self.window is not None and dialog.windowHandle():
            dialog.windowHandle().setTransientParent(self.window)
            if not isinstance(dialog, QFileDialog):
                dialog.adjustSize() if isinstance(dialog, QMessageBox) else None
                place = QRect(dialog.pos(), dialog.size())
                place.moveCenter(self.window.geometry().center())
                dialog.move(place.topLeft())
        return dialog.exec()

    @contextmanager
    def quiet(self):
        """Nothing new starts while a dialog is open that may change the engine."""
        q = self.s.work.queue
        before = q.held
        q.held = before or "A dialog is open."
        try:
            yield
        finally:
            q.held = before
            q.next()

    def tell(self, title: str, text: str, detail: str = "", kind=QMessageBox.Icon.Warning) -> None:
        box = QMessageBox(kind, title, text, QMessageBox.StandardButton.Ok)
        box.setInformativeText(detail)
        self.run(box)

    def ask(self, title: str, text: str, yes: str, no: str = "Cancel", detail: str = "") -> bool:
        box = QMessageBox(QMessageBox.Icon.Question, title, text, QMessageBox.StandardButton.NoButton)
        box.setInformativeText(detail)
        accept = box.addButton(yes, QMessageBox.ButtonRole.AcceptRole)
        box.addButton(no, QMessageBox.ButtonRole.RejectRole)
        self.run(box)
        return box.clickedButton() is accept

    def save_first(self) -> str:
        """``save``, ``drop`` or ``cancel``."""
        box = QMessageBox(QMessageBox.Icon.Question, "Save your work?", "Your paint and settings are not saved.",
                          QMessageBox.StandardButton.NoButton)
        box.setInformativeText("Finished previews are kept either way.")
        save = box.addButton("Save", QMessageBox.ButtonRole.AcceptRole)
        drop = box.addButton("Don't save", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        self.run(box)
        return "save" if box.clickedButton() is save else "drop" if box.clickedButton() is drop else "cancel"

    def pick(self, title: str, start: str, filters: str, save: bool = False) -> str:
        """The system's own dialog. Returns an empty text if nothing was chosen."""
        dialog = QFileDialog(None, title, "", filters)
        dialog.setFileMode(QFileDialog.FileMode.AnyFile if save else QFileDialog.FileMode.ExistingFile)
        if save:
            dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
            dialog.setDefaultSuffix(filters.split("*.")[-1].rstrip(")"))
        path = Path(start) if start else None
        if path and path.is_dir():
            dialog.setDirectory(str(path))
        elif path:
            dialog.setDirectory(str(path.parent))
            dialog.selectFile(path.name)
        return dialog.selectedFiles()[0] if self.run(dialog) and dialog.selectedFiles() else ""

    def pick_many(self, title: str, start: str, filters: str) -> list[str]:
        dialog = QFileDialog(None, title, start, filters)
        dialog.setFileMode(QFileDialog.FileMode.ExistingFiles)
        return dialog.selectedFiles() if self.run(dialog) else []

    def queue_unsaved(self, jobs: int, why: str, copies: str = "") -> str:
        """Closing while the queue is not on disk. ``retry``, ``elsewhere``, ``back`` or ``close``. ``copies``: the
        list itself is saved, and this says whose copy of the project is not with it."""
        box = QMessageBox(QMessageBox.Icon.Warning, "The queue is not saved",
                          f"{jobs} job{'s' * (jobs != 1)} in the queue would be lost.",
                          QMessageBox.StandardButton.NoButton)
        what = (f"The list of jobs is saved, but {copies} Without it {'that job' if jobs == 1 else 'those jobs'} "
                "cannot go on the next time." if copies else "The list of jobs could not be written to disk.")
        box.setInformativeText(f"{what} {why}.\n\nFinished results are kept in any case, and so are jobs that were "
                               "saved before. You can try again, keep the queue in another folder, or go back.")
        retry = box.addButton("Try again", QMessageBox.ButtonRole.AcceptRole)
        elsewhere = box.addButton("Keep it elsewhere…", QMessageBox.ButtonRole.ActionRole)
        back = box.addButton("Go back", QMessageBox.ButtonRole.RejectRole)
        close = box.addButton("Close without saving", QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(retry)
        box.setEscapeButton(back)
        self.run(box)
        clicked = box.clickedButton()
        return "retry" if clicked is retry else "close" if clicked is close else \
            "elsewhere" if clicked is elsewhere else "back"

    def pick_folder(self, title: str, start: str) -> str:
        dialog = QFileDialog(None, title, start)
        dialog.setFileMode(QFileDialog.FileMode.Directory)
        dialog.setOption(QFileDialog.Option.ShowDirsOnly)
        return dialog.selectedFiles()[0] if self.run(dialog) and dialog.selectedFiles() else ""

    # -- files
    def choose(self) -> None:
        if name := self.pick("Open video or project", self.s.store.value("folder", ""), VIDEO_FILTER):
            self.s.open(name)

    def project_name(self) -> str:
        s = self.s
        start = s.project_path or Path(s.info.path).with_suffix(".cleanframe")
        return self.pick("Save project", str(start), PROJECT_FILTER, save=True)

    def find_video(self, project: str, was: str) -> None:
        if self.ask("Where is the video?", f"The video of this project is no longer at:\n{was}", "Find it…") and (
                name := self.pick(f"Find {Path(was).name}", str(Path(project).parent), VIDEO_FILTER)):
            self.s.open(project, name)

    def recover(self) -> None:
        from ..ui.storage import RecoverDialog

        if not recoverable():
            return self.s.say("There is no unsaved work to recover.")
        dialog = RecoverDialog(None)
        if self.run(dialog) and dialog.chosen:
            self.s.open(str(dialog.chosen.file))
        self.s.look_for_rescue()

    def save_mask(self) -> None:
        import cv2

        layer, source = self.s.edit.document.layer, Path(self.s.info.path)
        name = self.pick("Save paint as a picture", str(source.with_name(f"{source.stem} - {layer.name}.png")), PNG,
                         save=True)
        if name:
            try:
                Path(name).write_bytes(cv2.imencode(".png", layer.bitmap)[1].tobytes())
                self.s.say("Saved. White marks what is removed.", kind="done")
            except OSError as exc:
                self.s.problem("Not saved", f"The picture could not be saved.\n\n{exc}")

    def load_mask(self) -> None:
        from .editor import picture_to_bitmap

        name = self.pick("Use a picture as paint: white is removed", self.s.store.value("folder", ""), PICTURE_FILTER)
        if not name:
            return
        try:
            bitmap = picture_to_bitmap(np.fromfile(name, np.uint8))
        except OSError:
            bitmap = None
        if bitmap is None:
            return self.s.problem("Not a picture", "This file could not be read as a picture.")
        self.s.edit.document.replace_bitmap(bitmap)
        self.s.edit.edited()
        if not bitmap.any():
            self.s.say("That picture is all black, so nothing is painted.", kind="warn")

    def load_areas(self) -> None:
        name = self.pick(borrow.TITLE, self.s.store.value("folder", ""), PROJECT_FILTER)
        if not name:
            return
        try:
            told = borrow.take_areas(self.s.edit.document, name)
        except CleanFrameError as exc:
            return self.s.problem("No areas were added", exc.full_text())
        self.s.edit.edited()
        self.s.say(told, action="undo", button="Undo", kind="done")

    # -- export
    def export(self, span: tuple[int, int] | None = None) -> None:
        """``span``: the range that is chosen at first, if not the project's."""
        s = self.s
        painted = bool(s.edit.document.used_layers())
        if not painted and not s.info.subtitles:
            return s.say("There is nothing to export yet. Paint over what should disappear first.",
                         action="tool.brush", button="Take the brush")
        if s.encoders is None:
            s.say("Checking which formats this computer can write…")
            return s.look_for_encoders(lambda: self.export(span))
        self._export(painted, span)

    def _export(self, painted: bool, span: tuple[int, int] | None) -> None:
        from ..ui.dialogs import ExportDialog, Options

        s = self.s
        s.play.halt()
        layer, work, between = s.edit.document.layer, s.work, s.line.between_markers()
        here = work.here() or work.preview
        spans = [("Current preview", here, "" if here else "none yet"),
                 ("Loop range", s.loop, "" if s.loop else "none yet"),
                 (f"Time of “{layer.name}”", (layer.start, layer.stop), ""),
                 ("Between the markers around the playhead", between, "" if between else "none")]
        if s.part:
            spans.insert(0, ("Export range", s.part, ""))
        if span and all(span != known for _, known, _ in spans):
            spans.insert(0, ("This section", span, ""))
        folders = [f for f in s.prefs.get("export_folders") if Path(f).is_dir()]
        dialog = ExportDialog(None, s.info, s.index, s.encoders, painted, s.store.value("export_folder", ""), Options(
            spans, span or s.part, s.play.position, self._unfinished, s.prefs.get("export_name"),
            s.project_path.stem if s.project_path else "", s.prefs.get("export_last"), folders, work.targets()))
        with self.quiet():
            if not self.run(dialog):
                return
            target, settings, clean = dialog.result_settings()
        if dialog.span != s.part:
            s.line.set_part(dialog.span)
            s.touch()
        s.prefs.set("export_last", dialog.remember())
        folder = str(Path(target).parent)
        s.prefs.set("export_folders", [folder, *(f for f in s.prefs.get("export_folders") if f != folder)][:8])
        if clean and not s.work.ready_for(s.edit.document.used_layers()):
            return
        s.store.setValue("export_folder", str(Path(target).parent))
        s.work.export(target, settings, clean, dialog.span, dialog.replace, dialog.recover.isChecked())

    def _unfinished(self, a: int, b: int) -> str:
        flags = self.s.work.found.overall
        if flags is None:
            return ""
        left = int(((flags[a:b] > 0) & (flags[a:b] < 3)).sum())
        return (f"{left:,} frames are not finished yet. They are made first, as part of the export. Finished ones are "
                "used as they are.") if left else "Everything in it is finished, so only the file has to be written."

    # -- the app
    def _busy(self) -> bool:
        return self.s.work.queue.running() is not None

    def components(self) -> None:
        from ..ui.components import ComponentsDialog

        s = self.s
        if runtimes.managed() and not runtimes.ready() and not self._busy():
            return self.setup()
        with self.quiet():
            model = BACKENDS[s.edit.settings().backend].model_id or ""
            self.run(ComponentsDialog(None, s.engine, model, busy=self._busy()))
        s.components_changed()

    def setup(self) -> None:
        from ..ui.setup import SetupDialog

        s = self.s
        with self.quiet():
            dialog = SetupDialog(None, s.engine, s.store)
            self.run(dialog)
        if dialog.restart_needed:
            self.tell("Start CleanFrame again", "CleanFrame closes now.", "When you start it again, it uses the shared "
                      "components, results and settings.", QMessageBox.Icon.Information)
            self.window.close()
        s.components_changed()

    def storage(self) -> None:
        from ..ui.storage import StorageDialog

        s = self.s
        self.run(StorageDialog(None, s.project_id, s.info.fingerprint if s.info else "",
                               lambda: s.work.found.recipes, s.work.clear, s.engine, self._busy()))
        s.work.check()

    def about(self) -> None:
        from ..ui.about import AboutDialog

        self.run(AboutDialog(None, self.s.engine, self.updates))

    def updates(self, releases: list | None = None) -> None:
        from ..ui.updates import UpdateDialog

        self.run(UpdateDialog(None, self.s.store, releases or self.s.releases))


__all__ = ["Dialogs", "planar_format"]
