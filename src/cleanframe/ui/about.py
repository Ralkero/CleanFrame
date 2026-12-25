"""About CleanFrame, what it found on this computer, and the licences of what it contains."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QListWidget,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .. import __version__, about, paths
from ..components import runtimes
from ..desk.engine import Engine
from ..hardware import inspect
from ..models import CATALOG, installed
from . import theme
from .widgets import button, label, link, size_window


class AboutDialog(QDialog):
    def __init__(self, parent: QWidget | None, engine: Engine, show_updates, tab: int = 0) -> None:
        super().__init__(parent)
        self.setWindowTitle("About CleanFrame")
        size_window(self, (640, 520), (640, 520))
        self.engine, self.show_updates = engine, show_updates
        box = QVBoxLayout(self)
        self.tabs = QTabWidget()
        for title, build in (("About", self._about), ("This computer", self._computer), ("Licences", self._licences)):
            page = QWidget()
            inside = QVBoxLayout(page)
            inside.setSpacing(12)
            build(inside)
            self.tabs.addTab(page, title)
        self.tabs.setCurrentIndex(tab)
        box.addWidget(self.tabs)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        box.addWidget(close)

    def _table(self, rows) -> QGridLayout:
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setColumnStretch(1, 1)
        for n, (name, value) in enumerate(rows):
            grid.addWidget(label(name, "muted"), n, 0, Qt.AlignmentFlag.AlignTop)
            text = label(value, "", True)
            text.setOpenExternalLinks(True)
            text.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
            grid.addWidget(text, n, 1)
        return grid

    def _about(self, box: QVBoxLayout) -> None:
        head = QHBoxLayout()
        art = label()
        art.setPixmap(theme.app_icon().pixmap(72, 72))
        head.addWidget(art)
        head.addSpacing(12)
        name = QVBoxLayout()
        name.addWidget(label("CleanFrame", "hero"))
        name.addWidget(label(f"Version {__version__}", "muted"))
        head.addLayout(name, 1)
        box.addLayout(head)
        box.addWidget(label("Paint over something in a video, and CleanFrame rebuilds what was behind it. Everything "
                            "runs on this computer.", "", True))
        made = about.build()
        kind = {"installed": "Installed", "portable": "Portable", "source": "Running from source"}[about.kind()]
        box.addLayout(self._table((
            ("Release channel", about.channel()), ("Kind", kind),
            ("Build", made["number"] or "–"), ("Source version", made["commit"] or "–"), ("Built", made["date"] or "–"),
            ("Project page", link("github.com/Ralkero/CleanFrame", about.REPOSITORY)),
            ("Releases", link("All versions", about.RELEASES)),
            ("Something wrong?", link("Report a problem", about.ISSUES)),
            ("Licence", "CleanFrame's own code: MIT. Contents of the Windows app: see Licences."))))
        box.addStretch()
        row = QHBoxLayout()
        look = button("Check for updates…")
        look.clicked.connect(self.show_updates)
        row.addWidget(look)
        row.addStretch()
        box.addLayout(row)

    def _computer(self, box: QVBoxLayout) -> None:
        c, w = inspect(), self.engine.hardware
        folder = runtimes.active()
        tested = runtimes.last_result(folder)
        engine = runtimes.catalog()[runtimes.active_id()].name if runtimes.active_id() in runtimes.catalog() else \
            "Not installed" if runtimes.managed() else "From the Python environment"
        working = (f"Yes, on {w['gpu']}" if "cuda" in w.get("devices", []) else "No, AI runs on the processor"
                   ) if w.get("torch") else "Not checked" if not w else "No AI engine is running"
        models = [f"{m.name}{' (tested)' if tested.get('engines', {}).get(m.id, {}).get('ok') else ''}"
                  for m in CATALOG.values() if installed(m.id)]
        box.addLayout(self._table((
            ("System", c.system), ("Processor", f"{c.processor}, {c.memory / 2**30:.0f} GB memory"),
            ("Graphics", "\n".join(f"{g.name}, {g.memory / 2**30:.0f} GB, driver {g.driver}" for g in c.cards) or "–"),
            ("AI engine", " · ".join(t for t in (engine, w.get("torch", ""), w.get("compute", "")) if t)),
            ("Graphics acceleration", working), *((("Problem", w["problem"]),) if w.get("problem") else ()),
            ("Models", ", ".join(models) or "None"), ("Components", str(paths.components_dir())),
            ("Settings and logs", str(paths.home())))))
        box.addWidget(label("The report for a bug contains this information and the last lines of the logs. Names of "
                            "people, folders and videos are taken out. It is only copied or saved, never sent. Have a "
                            "look at it before you post it.", "muted", True))
        box.addStretch()
        row = QHBoxLayout()
        self.copy_button = button("Copy report", "To the clipboard, for a bug report on GitHub", "primary")
        self.copy_button.clicked.connect(self._copy)
        save = button("Save report…")
        save.clicked.connect(self._save)
        logs = button("Open logs folder")
        logs.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(paths.logs_dir()))))
        for b in (self.copy_button, save, logs):
            row.addWidget(b)
        row.addStretch()
        box.addLayout(row)

    def _licences(self, box: QVBoxLayout) -> None:
        folder = about.licenses_folder()
        box.addWidget(label("CleanFrame's own code is under the MIT License. The Windows app also contains the parts "
                            "listed here. Because its video encoders are under the GPL, the app as a whole may be "
                            "passed on under the terms of the GPL, version 3.", "muted", True))
        row = QHBoxLayout()
        self.list = QListWidget()
        self.list.setFixedWidth(210)
        self.list.setStyleSheet("QListWidget::item { padding: 5px; }")
        self.text = QTextBrowser()
        self.text.setOpenExternalLinks(True)
        row.addWidget(self.list)
        row.addWidget(self.text, 1)
        box.addLayout(row, 1)
        files = sorted(folder.rglob("*"), key=lambda f: (f.parent != folder, f.as_posix().lower())) if folder else []
        self.files = {f.relative_to(folder).as_posix(): f for f in files if f.is_file() and f.suffix != ".json"}
        self.list.addItems(list(self.files))
        self.list.currentTextChanged.connect(self._read)
        self.list.setCurrentRow(0)

    def _read(self, name: str) -> None:
        file: Path | None = self.files.get(name)
        if file:
            text = file.read_text("utf-8", "replace")
            self.text.setMarkdown(text) if file.suffix == ".md" else self.text.setPlainText(text)

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(about.report(self.engine.hardware))
        self.copy_button.setText("Copied")

    def _save(self) -> None:
        name, _ = QFileDialog.getSaveFileName(self, "Save report", str(Path.home() / "CleanFrame report.txt"),
                                              "Text (*.txt)")
        if name:
            Path(name).write_text(about.report(self.engine.hardware, 400), "utf-8")
