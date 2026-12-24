"""Seeing and clearing what CleanFrame keeps on disk, and getting unsaved work back."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from .. import paths
from ..errors import CleanFrameError
from ..pipeline.store import Library
from .dialogs import ask, tell
from .session import Recoverable, recoverable
from .widgets import button, label, line


def size_text(n: int) -> str:
    return f"{n / 1e9:,.1f} GB" if n >= 1e9 else f"{n / 1e6:,.0f} MB" if n >= 1e6 else f"{n / 1e3:,.0f} KB"


class _Measure(QThread):
    done = Signal(object, str)

    def __init__(self, project_id: str, fingerprint: str, recipes: set[str]) -> None:
        super().__init__()
        self.args = project_id, fingerprint, set(recipes)

    def run(self) -> None:
        try:
            self.done.emit(Library().usage(*self.args), "")
        except CleanFrameError as exc:
            self.done.emit(None, exc.full_text())
        except OSError as exc:
            self.done.emit(None, str(exc))


class StorageDialog(QDialog):
    """``clear(what, then)`` asks the user, then deletes. The window provides it, because the worker does the work."""

    ROWS = (("project", "This project's results"), ("unused", "  of which earlier versions, not used now"),
            ("total", "All finished results"), ("temporary", "Temporary files"),
            ("old", "Results of version 0.1"), ("free", "Free on this disk"))

    def __init__(self, parent: QWidget, project_id: str, fingerprint: str, recipes: Callable[[], set[str]],
                 clear: Callable[[str, Callable[[], None]], None], engine, busy: bool) -> None:
        super().__init__(parent)
        self.setWindowTitle("Storage")
        self.setMinimumWidth(560)
        self.project = project_id, fingerprint
        self.recipes, self.engine = recipes, engine
        self._threads: list[_Measure] = []
        box = QVBoxLayout(self)
        box.setSpacing(12)
        box.addWidget(label("Finished results are kept until you clear them here, so nothing has to be rendered twice. "
                            "CleanFrame never deletes them by itself.", "muted", True))
        grid = QGridLayout()
        self.values = {}
        for n, (key, text) in enumerate(self.ROWS):
            grid.addWidget(label(text), n, 0)
            self.values[key] = label("…")
            self.values[key].setMinimumWidth(90)
            self.values[key].setAlignment(Qt.AlignmentFlag.AlignRight)
            grid.addWidget(self.values[key], n, 1, Qt.AlignmentFlag.AlignRight)
        grid.setColumnStretch(0, 1)
        box.addLayout(grid)
        box.addWidget(line())
        self.actions_ = []
        have = bool(project_id)
        for text, tip, what, allowed in (
            ("Clear earlier versions…", "Results of paint and settings this project no longer uses", "unused", have),
            ("Clear this project's results…", "Everything finished for this project", "project", have),
            ("Clear temporary files…", "Quick checks, unfinished and damaged files", "temporary", True),
            ("Clear results of version 0.1…", "This version cannot use them, see the note below", "old", True),
        ):
            b = button(text, tip)
            b.clicked.connect(lambda _=False, w=what: clear(w, self.measure))
            b.setEnabled(allowed and not busy)
            self.actions_.append(b)
        for pair in (self.actions_[:2], self.actions_[2:]):
            row = QHBoxLayout()
            for b in pair:
                row.addWidget(b)
            box.addLayout(row)
        self.old_note = label("Version 0.1 chose its runs of frames by where a preview began, so its results cannot be "
                              "combined with new ones without visible seams. They are kept until you clear them.",
                              "muted", True)
        box.addWidget(self.old_note)
        box.addWidget(line())
        self.place = label("", "muted", True)
        box.addWidget(self.place)
        row = QHBoxLayout()
        show = button("Open folder", "Show the results in the file manager")
        show.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.folder)))
        self.move_button = button("Move to another folder…", "Copy all results somewhere else and use that from now on")
        self.move_button.clicked.connect(self._move)
        self.move_button.setEnabled(not busy)
        row.addWidget(show)
        row.addWidget(self.move_button)
        row.addStretch()
        box.addLayout(row)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.hide()
        box.addWidget(self.bar)
        if busy:
            box.addWidget(label("Clearing and moving are possible when the current job has finished.", "warning", True))
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        box.addWidget(close)
        self.measure()

    def measure(self) -> None:
        try:
            self.folder = str(paths.results_dir())
        except CleanFrameError as exc:
            self.folder = ""
            self.place.setText(exc.full_text())
            return
        self.place.setText(f"Results are kept in {self.folder}")
        thread = _Measure(*self.project, self.recipes())
        thread.done.connect(self._measured)
        self._threads.append(thread)
        thread.start()

    def _measured(self, usage, error: str) -> None:
        for key, widget in self.values.items():
            widget.setText(size_text(getattr(usage, key)) if usage else "–")
        if error:
            self.place.setText(error)
        if usage:
            self.actions_[3].setVisible(usage.old > 0)
            self.old_note.setVisible(usage.old > 0)

    def _move(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose an empty folder for finished results")
        if not folder:
            return
        self.move_button.setEnabled(False)
        self.bar.show()

        def finish(*_args) -> None:
            self.bar.hide()
            self.move_button.setEnabled(True)
            self.measure()

        def fail(message: str, hint: str) -> None:
            finish()
            tell(self, "Not moved", message, hint)

        self.engine.request("move_results", folder=folder, done=finish, failed=fail, cancelled=finish,
                            progress=lambda _s, f: self.bar.setValue(int(f * 1000)))

    def reject(self) -> None:
        for thread in self._threads:
            thread.wait()
        super().reject()


class RecoverDialog(QDialog):
    """Pick a session that was closed or crashed without being saved."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle("Recover unsaved work")
        self.setMinimumWidth(520)
        self.chosen: Recoverable | None = None
        box = QVBoxLayout(self)
        box.addWidget(label("Paint, times and settings from sessions that were not saved. Their finished previews are "
                            "still there.", "muted", True))
        self.list = QListWidget()
        self.list.setStyleSheet("QListWidget::item { padding: 8px; }")
        for item in recoverable():
            when = time.strftime("%d %B %Y, %H:%M", time.localtime(item.changed))
            name = Path(item.saved_as or item.video).name
            entry = QListWidgetItem(f"{name}\n{when}{'   (CleanFrame did not close normally)' if item.crashed else ''}")
            entry.setData(Qt.ItemDataRole.UserRole, item)
            self.list.addItem(entry)
        self.list.setCurrentRow(0)
        self.list.itemDoubleClicked.connect(lambda _i: self._open())
        box.addWidget(self.list)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        forget = buttons.addButton("Forget this one…", QDialogButtonBox.ButtonRole.ResetRole)
        forget.clicked.connect(self._forget)
        go = buttons.addButton("Open", QDialogButtonBox.ButtonRole.AcceptRole)
        go.setObjectName("primary")
        buttons.accepted.connect(self._open)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)

    def _open(self) -> None:
        if item := self.list.currentItem():
            self.chosen = item.data(Qt.ItemDataRole.UserRole)
            self.accept()

    def _forget(self) -> None:
        item = self.list.currentItem()
        if item and ask(self, "Forget it?", "This deletes the paint and settings of that session. Its finished "
                                            "previews are not deleted.", "Forget"):
            file = item.data(Qt.ItemDataRole.UserRole).file
            file.unlink(missing_ok=True)
            file.with_suffix(".json").unlink(missing_ok=True)
            self.list.takeItem(self.list.row(item))
