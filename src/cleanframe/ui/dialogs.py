"""Export and messages."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from ..media import FrameIndex, MediaInfo
from ..media.writer import ENCODERS, QUALITY_LABELS, can_copy, default_suffix
from ..pipeline.export import estimate_size
from ..project import ExportSettings
from .widgets import button, label

SUFFIXES = {".mp4": "MP4 (plays everywhere)", ".mkv": "MKV (keeps every track)", ".mov": "MOV", ".webm": "WebM"}


def tell(parent: QWidget, title: str, text: str, detail: str = "", kind=QMessageBox.Icon.Information) -> None:
    box = QMessageBox(kind, title, text, QMessageBox.StandardButton.Ok, parent)
    box.setInformativeText(detail)
    box.exec()


def ask(parent: QWidget, title: str, text: str, yes: str, no: str = "Cancel") -> bool:
    box = QMessageBox(QMessageBox.Icon.Question, title, text, QMessageBox.StandardButton.NoButton, parent)
    accept = box.addButton(yes, QMessageBox.ButtonRole.AcceptRole)
    box.addButton(no, QMessageBox.ButtonRole.RejectRole)
    box.exec()
    return box.clickedButton() is accept


class ExportDialog(QDialog):
    def __init__(self, parent: QWidget, info: MediaInfo, index: FrameIndex, encoders: list[str],
                 can_clean: bool, folder: str = "", extra: str = "") -> None:
        """``extra`` is something else to know before starting."""
        super().__init__(parent)
        self.extra = extra
        self.setWindowTitle("Export video")
        self.setMinimumWidth(520)
        self.info, self.index, self.encoders = info, index, encoders
        source = Path(info.path)
        box = QVBoxLayout(self)
        box.setSpacing(12)
        form = QFormLayout()
        form.setSpacing(10)
        box.addLayout(form)

        self.path = QLineEdit(str(Path(folder or source.parent) / f"{source.stem} - cleaned{default_suffix(info)}"))
        browse = button("Browse…")
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.path)
        row.addWidget(browse)
        form.addRow("Save as", row)
        self.container = QComboBox()
        for suffix, text in SUFFIXES.items():
            self.container.addItem(text, suffix)
        self.container.setCurrentIndex(self.container.findData(default_suffix(info)))
        self.container.currentIndexChanged.connect(self._container_changed)
        form.addRow("Format", self.container)
        self.codec = QComboBox()
        self.codec.currentIndexChanged.connect(self._codec_changed)
        form.addRow("Video codec", self.codec)
        self.quality = QComboBox()
        self.quality.currentIndexChanged.connect(self._describe)
        form.addRow("Quality", self.quality)
        self.clean = QCheckBox("Remove the painted areas")
        self.clean.setChecked(can_clean)
        self.clean.setEnabled(can_clean)
        self.clean.setToolTip("" if can_clean else "Nothing is painted, so only the subtitle tracks can be changed.")
        self.subtitles = QCheckBox("Keep separate subtitle tracks")
        self.subtitles.setChecked(True)
        if info.subtitles:
            form.addRow("", self.clean)
            form.addRow("", self.subtitles)
        self.note = label("", "muted", True)
        box.addWidget(self.note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.go = buttons.addButton("Export", QDialogButtonBox.ButtonRole.AcceptRole)
        self.go.setObjectName("primary")
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        self._container_changed()

    def _suffix(self) -> str:
        return self.container.currentData()

    def _browse(self) -> None:
        name, _ = QFileDialog.getSaveFileName(self, "Save cleaned video", self.path.text(),
                                              f"{SUFFIXES[self._suffix()]} (*{self._suffix()})",
                                              options=QFileDialog.Option.DontConfirmOverwrite)
        if name:
            self.path.setText(name)
            i = self.container.findData(Path(name).suffix.lower())
            if i >= 0:
                self.container.setCurrentIndex(i)

    def _container_changed(self) -> None:
        self.path.setText(str(Path(self.path.text()).with_suffix(self._suffix())))
        family = {"libdav1d": "av1"}.get(self.info.codec, self.info.codec)
        choices = [e for e in ENCODERS if e.id in self.encoders and self._suffix() in e.containers]
        # The source's own codec first; HDR and 10-bit video otherwise prefers HEVC.
        choices.sort(key=lambda e: (e.family != family or e.hardware, e.hardware,
                                    self.info.bit_depth > 8 and e.family != "hevc"))
        self.codec.blockSignals(True)
        self.codec.clear()
        for e in choices:
            self.codec.addItem(e.label, e)
        self.codec.blockSignals(False)
        self._codec_changed()

    def _codec_changed(self) -> None:
        e = self.codec.currentData()
        self.quality.blockSignals(True)
        self.quality.clear()
        for name in e.quality if e else ():
            self.quality.addItem(QUALITY_LABELS[name], name)
        self.quality.setCurrentIndex(max(0, self.quality.findData("high")))
        self.quality.blockSignals(False)
        self._describe()

    def _describe(self) -> None:
        self.go.setEnabled(self.codec.count() > 0)
        if not self.codec.count():
            self.note.setText("No encoder on this computer can save this video in that format. Try MKV.")
            return
        size = estimate_size(self.info, len(self.index), self.quality.currentData())
        lines = [f"Roughly {size / 1e6:,.0f} MB. Resolution and timing stay the same."]
        lost = [t for t in [*self.info.audio, *self.info.subtitles] if not can_copy(t.kind, t.codec, self._suffix())]
        if self.info.audio and not any(t.kind == "audio" for t in lost):
            lines.append("Audio is copied without any loss.")
        for t in lost:
            lines.append(f"⚠ This format cannot hold the {t.kind} track “{t.label()}”. Choose MKV to keep it.")
        self.note.setText("\n".join([*lines, self.extra] if self.extra else lines))

    def _accept(self) -> None:
        target = Path(self.path.text())
        if target.suffix.lower() != self._suffix():
            target = Path(f"{target}{self._suffix()}")
            self.path.setText(str(target))
        if target.resolve() == Path(self.info.path):
            tell(self, "Choose another name", "That would replace your original video.",
                 "Pick a different name or folder.", QMessageBox.Icon.Warning)
            return
        if not target.parent.is_dir():
            tell(self, "Folder not found", f"This folder does not exist:\n{target.parent}",
                 kind=QMessageBox.Icon.Warning)
            return
        if target.exists() and not ask(self, "Replace file?", f"“{target.name}” already exists.", "Replace it"):
            return
        self.accept()

    def result_settings(self) -> tuple[str, ExportSettings, bool]:
        return (self.path.text(), ExportSettings(self.codec.currentData().id, self.quality.currentData(),
                                                 self.subtitles.isChecked()), self.clean.isChecked())


def reveal(path: str) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))
