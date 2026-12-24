"""Export, model management and messages."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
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
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from ..media import FrameIndex, MediaInfo
from ..media.writer import ENCODERS, QUALITY_LABELS, can_copy, default_suffix
from ..models import CATALOG, installed, remove, verify
from ..pipeline.export import estimate_size
from ..project import ExportSettings
from .engine import Engine
from .widgets import button, label, line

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
                 can_clean: bool, folder: str = "") -> None:
        super().__init__(parent)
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
        self.note.setText("\n".join(lines))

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


class ModelsDialog(QDialog):
    """Install, check and remove AI models, with their licences."""

    def __init__(self, parent: QWidget, engine: Engine, focus: str = "") -> None:
        super().__init__(parent)
        self.setWindowTitle("AI models")
        self.setMinimumWidth(560)
        self.engine = engine
        self.busy = ""
        self.rows: dict[str, dict] = {}
        box = QVBoxLayout(self)
        box.setSpacing(12)
        box.addWidget(label("Models are downloaded once from their authors' pages, checked, and then work offline.",
                            "muted", True))
        for spec in CATALOG.values():
            box.addWidget(line())
            head = QHBoxLayout()
            head.addWidget(label(f"{spec.name}  ·  {spec.size / 1e6:.0f} MB", "heading"))
            head.addStretch()
            state = label("", "muted")
            head.addWidget(state)
            box.addLayout(head)
            box.addWidget(label(spec.summary, "", True))
            licence = label(f'Licence: <a href="{spec.license_url}" style="color:#6aaef8">{spec.license}</a>. '
                            f"{spec.license_note}", "muted", True)
            licence.setOpenExternalLinks(True)
            box.addWidget(licence)
            row = QHBoxLayout()
            agree = QCheckBox("I will only use it for non-commercial work")
            agree.setVisible(not spec.commercial_use)
            row.addWidget(agree)
            row.addStretch()
            bar = QProgressBar()
            bar.setTextVisible(False)
            bar.setRange(0, 1000)
            bar.hide()
            row.addWidget(bar)
            check = button("Check files", "Read every file again and compare its checksum")
            drop = button("Remove", "Delete this model from the computer")
            get = button("Install", name="primary" if spec.id == focus else "")
            for b in (check, drop, get):
                row.addWidget(b)
            box.addLayout(row)
            get.clicked.connect(lambda _=False, m=spec.id: self._install(m))
            drop.clicked.connect(lambda _=False, m=spec.id: self._remove(m))
            check.clicked.connect(lambda _=False, m=spec.id: self._check(m))
            agree.toggled.connect(self._refresh)
            self.rows[spec.id] = {"state": state, "agree": agree, "bar": bar, "get": get, "drop": drop, "check": check}
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        box.addWidget(close)
        self._refresh()

    def _refresh(self) -> None:
        for model, row in self.rows.items():
            have, spec = installed(model), CATALOG[model]
            row["state"].setText("Installing…" if self.busy == model else "Installed" if have else "Not installed")
            row["agree"].setVisible(not spec.commercial_use and not have)
            row["get"].setVisible(not have)
            row["get"].setEnabled(not self.busy and (spec.commercial_use or row["agree"].isChecked()))
            row["get"].setToolTip("" if row["get"].isEnabled() else "Tick the box to accept the licence first")
            row["drop"].setVisible(have)
            row["check"].setVisible(have)
            row["bar"].setVisible(self.busy == model)

    def _install(self, model: str) -> None:
        self.busy = model
        bar = self.rows[model]["bar"]
        bar.setValue(0)

        def finish(*_args) -> None:
            self.busy = ""
            self._refresh()

        def fail(message: str, hint: str) -> None:
            finish()
            tell(self, "Not installed", message, hint, QMessageBox.Icon.Warning)

        self.engine.request("install_model", model=model, done=finish, failed=fail, cancelled=finish,
                            progress=lambda _s, f: bar.setValue(int(f * 1000)))
        self._refresh()

    def _remove(self, model: str) -> None:
        if ask(self, "Remove model?", f"Delete {CATALOG[model].name} from this computer? You can install it again.",
               "Remove"):
            self.engine.request("unload", done=lambda _r: None, failed=lambda *_a: None)
            remove(model)
            self._refresh()

    def _check(self, model: str) -> None:
        self.setCursor(Qt.CursorShape.WaitCursor)
        good = verify(model)
        self.unsetCursor()
        self.rows[model]["state"].setText("Installed, all files correct" if good else "Damaged: remove and reinstall")

    def reject(self) -> None:
        if self.busy:
            self.engine.control("cancel")
        super().reject()


def reveal(path: str) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))
