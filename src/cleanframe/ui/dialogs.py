"""Export and messages."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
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
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QMessageBox,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..desk import targets
from ..desk.words import clock, read_time
from ..media import FrameIndex, MediaInfo
from ..media.cut import sounds
from ..media.writer import ENCODERS, KEEP, QUALITY_LABELS, Encoder, can_copy, can_keep, default_suffix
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


KEPT = Encoder(KEEP, "Keep the pictures as they are, without any loss", "", tuple(SUFFIXES),
               {"lossless": {}})


@dataclass
class Options:
    """What the new window knows beyond the video itself."""

    spans: list[tuple[str, tuple[int, int], str]] = field(default_factory=list)  # Name, frames, why not.
    span: tuple[int, int] | None = None  # What is chosen at first. None is the entire video.
    here: int = 0  # The playhead.
    unfinished: Callable[[int, int], str] = lambda _a, _b: ""  # What else to know about a range.
    pattern: str = targets.USUAL
    project: str = ""
    last: dict = field(default_factory=dict)  # Choices of the last export: suffix, encoder, quality, subtitles.
    folders: list[str] = field(default_factory=list)  # Used before, newest first.
    taken: list[str] = field(default_factory=list)  # Where exports in the queue will go.


class ExportDialog(QDialog):
    def __init__(self, parent: QWidget, info: MediaInfo, index: FrameIndex, encoders: list[str],
                 can_clean: bool, folder: str = "", options: Options | None = None) -> None:
        """Without ``options`` it is as simple as in the classic window: always the entire video."""
        super().__init__(parent)
        self.more = options
        self.o = o = options or Options()
        self.replace = False  # Whether the user agreed to replace an existing file.
        self._named = True  # The name still comes from the pattern.
        self.setWindowTitle("Export video")
        self.setMinimumWidth(520)
        self.info, self.index, self.encoders = info, index, encoders
        source = Path(info.path)
        box = QVBoxLayout(self)
        box.setSpacing(12)
        form = QFormLayout()
        form.setSpacing(10)
        box.addLayout(form)

        self.span = o.span
        if options:
            self._ranges(form)
        first = o.last.get("suffix") if o.last.get("suffix") in SUFFIXES else default_suffix(info)
        self.folder = Path(folder) if folder and Path(folder).is_dir() else source.parent
        self.path = QLineEdit(str(self.folder / f"video{first}"))
        self.path.textEdited.connect(self._typed)
        self.path.editingFinished.connect(self._follow_name)
        browse = button("Browse…")
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.path)
        row.addWidget(browse)
        if o.folders:
            recent = button("Recent")
            recent.setMenu(menu := QMenu(recent))
            for place in o.folders:
                menu.addAction(place, lambda p=place: self._into(Path(p)))
            row.addWidget(recent)
        form.addRow("Save as", row)
        self.container = QComboBox()
        for suffix, text in SUFFIXES.items():
            self.container.addItem(text, suffix)
        self.container.setCurrentIndex(self.container.findData(first))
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
        self.clean.toggled.connect(self._container_changed)
        self.clean.setToolTip("" if can_clean else "Nothing is painted, so only the subtitle tracks can be changed.")
        self.subtitles = QCheckBox("Keep separate subtitle tracks")
        self.subtitles.setChecked(can_clean and o.last.get("subtitles", True))
        self.subtitles.toggled.connect(lambda: self._describe())
        if info.subtitles:
            form.addRow("", self.clean)
            form.addRow("", self.subtitles)
        # Never remembered: a video that is not damaged needs it never, and a damaged one is told about first.
        self.recover = QCheckBox("Leave out frames that cannot be read")
        self.recover.setToolTip("For a damaged video. Normally an export that would be short of frames is not saved. "
                                "With this, it is saved without them, and you are told exactly which are missing.")
        self.recover.toggled.connect(lambda: self._describe())
        form.addRow("", self.recover)
        self.note = label("", "muted", True)
        box.addWidget(self.note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.go = buttons.addButton("Export", QDialogButtonBox.ButtonRole.AcceptRole)
        self.go.setObjectName("primary")
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        self._container_changed()
        if o.last.get("encoder"):
            n = next((n for n in range(self.codec.count()) if self.codec.itemData(n).id == o.last["encoder"]), -1)
            self.codec.setCurrentIndex(max(0, n))
        if (n := self.quality.findData(o.last.get("quality"))) >= 0:
            self.quality.setCurrentIndex(n)
        self._suggest()

    # -- which part
    def _ranges(self, form: QFormLayout) -> None:
        self.what = QComboBox()
        self.what.addItem("Entire video", None)
        chosen = self.o.span
        for name, span, why in self.o.spans:
            self.what.addItem(name + (f" ({why})" if why else ""), span)
            if why:
                self.what.model().item(self.what.count() - 1).setEnabled(False)
        self.what.addItem("Custom range", "custom")
        if chosen:
            same = next((n for n in range(self.what.count()) if self.what.itemData(n) == chosen), self.what.count() - 1)
            self.what.setCurrentIndex(same)
        self.what.currentIndexChanged.connect(self._range_picked)
        form.addRow("Export", self.what)
        self.bounds = QWidget()
        grid = QGridLayout(self.bounds)
        grid.setContentsMargins(0, 0, 0, 0)
        self.times, self.numbers = [], []
        for n, word in enumerate(("From", "To")):
            when, number, take = QLineEdit(), QSpinBox(), button("Playhead")
            number.setRange(1, len(self.index))
            when.setAccessibleName(f"{word}, time")
            number.setAccessibleName("First frame" if n == 0 else "Last frame")
            take.setToolTip(f"{'Begin' if n == 0 else 'End'} with the frame that is shown now")
            when.editingFinished.connect(lambda n=n: self._time_typed(n))
            number.valueChanged.connect(lambda v, n=n: self._bound(n, v - 1 + n))
            take.clicked.connect(lambda _=False, n=n: self._bound(n, self.o.here + n))
            parts = label(word), when, label("first frame" if n == 0 else "last frame"), number, take
            for column, w in enumerate(parts):
                grid.addWidget(w, n, column)
            self.times.append(when)
            self.numbers.append(number)
        self.length = label("", "muted", True)
        grid.addWidget(self.length, 2, 0, 1, 5)
        form.addRow("", self.bounds)
        self._show_range()

    def _range_picked(self) -> None:
        got = self.what.currentData()
        self.span = (self.span or (0, len(self.index))) if got == "custom" else tuple(got) if got else None
        self._show_range()
        self._container_changed()
        self._suggest()

    def _bound(self, n: int, edge: int) -> None:
        """One end was changed. ``edge`` counts the places between frames."""
        a, b = self.span or (0, len(self.index))
        a, b = (edge, b) if n == 0 else (a, edge)
        self.span = max(0, a), min(len(self.index), b)
        self.what.blockSignals(True)
        self.what.setCurrentIndex(self.what.count() - 1)
        self.what.blockSignals(False)
        self._show_range()
        self._describe()
        self._suggest()

    def _time_typed(self, n: int) -> None:
        edge = self._edge(self.times[n].text(), n)
        if edge is None:
            return self._show_range()
        if edge != (self.span or (0, len(self.index)))[n]:
            self._bound(n, edge)
        return None

    def _edge(self, text: str, n: int) -> int | None:
        text = text.strip().lower()
        if text.startswith("f") and text[1:].strip().isdigit():
            return min(max(0, int(text[1:]) - 1 + n), len(self.index))
        seconds = read_time(text)
        if seconds is None:
            return None
        i = self.index.at_time(seconds)  # The nearest place between two frames.
        return i + (seconds - self.index.time(i) > self.index.time(i + 1) - seconds)

    def _show_range(self) -> None:
        self.bounds.setVisible(self.span is not None)
        a, b = self.span or (0, len(self.index))
        for when, number, edge, value in zip(self.times, self.numbers, (a, b), (a + 1, b), strict=True):
            ms = round(self.index.time(edge) * 1000)
            when.setText(f"{ms // 3600000}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}.{ms % 1000:03d}")
            number.blockSignals(True)
            number.setValue(value)
            number.blockSignals(False)
        seconds = self.index.time(b) - self.index.time(a)
        self.length.setText(self._range_problem() or f"{seconds:.3f} seconds, {b - a:,} "
                                                     f"frame{'' if b - a == 1 else 's'}. The last frame is included.")
        self.adjustSize()

    def _range_problem(self) -> str:
        if self.span and self.span[0] >= self.span[1]:
            return "The range is empty: it has to begin before it ends."
        return ""

    # -- the name
    def _typed(self) -> None:
        self._named = False
        self._describe()

    def _follow_name(self) -> None:
        """Whoever writes “film.mkv” wants MKV, not “film.mkv.mp4”."""
        i = self.container.findData(Path(self.path.text().strip()).suffix.lower())
        if i >= 0 and i != self.container.currentIndex():
            self.container.setCurrentIndex(i)

    def _into(self, folder: Path) -> None:
        self.folder = folder
        self.path.setText(str(folder / Path(self.path.text()).name))
        self._suggest()

    def _suggest(self) -> None:
        """A name from the pattern that is still free, unless the user typed one."""
        if not self._named:
            return
        t, e = self.index.time, self.codec.currentData()
        only = targets.range_name(*map(t, self.span)) if self.span and not self._range_problem() else ""
        name = targets.fill(
            self.o.pattern, name=Path(self.info.path).stem, project=self.o.project or Path(self.info.path).stem,
            range=only, height=f"{self.info.display_size[1]}p", codec=e.family if e else "",
            quality=self.quality.currentData() or "")
        self.path.setText(str(targets.free(self.folder / f"{name}{self._suffix()}", self.o.taken) if self.more
                              else self.folder / f"{name}{self._suffix()}"))
        self._describe()

    def _suffix(self) -> str:
        return self.container.currentData()

    def _browse(self) -> None:
        name, _ = QFileDialog.getSaveFileName(self, "Save cleaned video", self.path.text(),
                                              f"{SUFFIXES[self._suffix()]} (*{self._suffix()})",
                                              options=QFileDialog.Option.DontConfirmOverwrite)
        if name:
            self.path.setText(name)
            self.folder, self._named = Path(name).parent, False
            self._follow_name()

    def _container_changed(self) -> None:
        self.path.setText(str(Path(self.path.text()).with_suffix(self._suffix())))
        family = {"libdav1d": "av1"}.get(self.info.codec, self.info.codec)
        chosen = self.codec.currentData()
        choices = [e for e in ENCODERS if e.id in self.encoders and self._suffix() in e.containers]
        # The source's own codec first; HDR and 10-bit video otherwise prefers HEVC.
        choices.sort(key=lambda e: (e.family != family or e.hardware, e.hardware,
                                    self.info.bit_depth > 8 and e.family != "hevc"))
        if self._can_keep():
            choices.insert(0, KEPT)
        self.codec.blockSignals(True)
        self.codec.clear()
        for e in choices:
            self.codec.addItem(e.label, e)
        if chosen in choices:
            self.codec.setCurrentIndex(choices.index(chosen))
        self.codec.blockSignals(False)
        self._codec_changed()

    def _can_keep(self) -> bool:
        """Nothing changes about the pictures, so they need not be encoded again."""
        return not self.clean.isChecked() and self.span is None and can_keep(self.info, self._suffix())

    def _codec_changed(self) -> None:
        e = self.codec.currentData()
        before = self.quality.currentData()
        self.quality.blockSignals(True)
        self.quality.clear()
        for name in e.quality if e else ():
            self.quality.addItem(QUALITY_LABELS[name], name)
        self.quality.setCurrentIndex(max(0, self.quality.findData(before if before and e is not KEPT and
                                                                  before in (e.quality if e else ()) else "high")))
        self.quality.setEnabled(e is not KEPT)
        self.quality.blockSignals(False)
        self._describe()

    def _describe(self) -> None:
        self.go.setEnabled(self.codec.count() > 0)
        if not self.codec.count():
            self.note.setText("No encoder on this computer can save this video in that format. Try MKV.")
            return
        a, b = self.span or (0, len(self.index))
        if problem := self._range_problem():
            self.go.setEnabled(False)
            self.note.setText(problem)
            return
        kept, share = self.codec.currentData() is KEPT, (b - a) / len(self.index)
        size = estimate_size(self.info, b - a, KEEP if kept else self.quality.currentData(), share)
        t, lines = self.index.time, []
        if self.span:
            lines.append(f"Only {targets.said(t(a), t(b), b - a)}, out of {clock(self.index.duration)}.")
        elif self.more:
            lines.append(f"The entire video: {clock(self.index.duration)}, {len(self.index):,} frames.")
        lines.append(f"Roughly {size / 1e6:,.0f} MB. " + (
            "Pictures and sound are copied without any loss." if kept else
            "The pictures are encoded again. Resolution and timing stay the same."))
        lines += self._others(a, b, kept)
        if self.clean.isChecked() and (extra := self.o.unfinished(a, b)):
            lines.append(extra)
        if self.recover.isChecked():
            lines.append("⚠ If frames cannot be read, the file will be shorter than this. You will be told which.")
        target = Path(self.path.text())
        if self.more and target.exists():
            lines.append(f"⚠ “{target.name}” exists already. You will be asked before it is replaced.")
        self.note.setText("\n".join(lines))

    def _others(self, a: int, b: int, kept: bool) -> list[str]:
        """What happens to the other tracks."""
        lines, wanted = [], self.info.subtitles if self.subtitles.isChecked() else []
        lost = [t for t in wanted if not can_copy(t.kind, t.codec, self._suffix())]
        if self.span:
            for plan in sounds(self.info, self.index, a, b, self._suffix()):
                if plan.how == "drop":
                    lost.append(plan.track)
                else:
                    which = f" “{plan.track.label()}”" if len(self.info.audio) > 1 else ""
                    lines.append(f"Sound{which}: {plan.text()}.")
        else:
            silent = [t for t in self.info.audio if not can_copy(t.kind, t.codec, self._suffix())]
            lost += silent
            if self.info.audio and not silent and not kept:
                lines.append("Audio is copied without any loss.")
        return lines + [f"⚠ This format cannot hold the {t.kind} track “{t.label()}”. Choose MKV to keep it."
                        for t in lost]

    def _accept(self) -> None:
        self._follow_name()
        target = Path(self.path.text().strip())
        if target.suffix.lower() != self._suffix():
            target = Path(f"{target}{self._suffix()}")
            self.path.setText(str(target))
        if targets.same_file(target, self.info.path):
            tell(self, "Choose another name", "That would replace your original video.",
                 "Pick a different name or folder.", QMessageBox.Icon.Warning)
            return
        if targets.clean(target.name) != target.name:
            tell(self, "Choose another name", "This name cannot be used for a file.",
                 f"“{targets.clean(target.name)}” would work.", QMessageBox.Icon.Warning)
            return
        if not target.parent.is_dir():
            tell(self, "Folder not found", f"This folder does not exist:\n{target.parent}",
                 kind=QMessageBox.Icon.Warning)
            return
        if trouble := targets.place_trouble(target):
            tell(self, "Choose another folder", trouble, kind=QMessageBox.Icon.Warning)
            return
        if targets.key(target) in {targets.key(p) for p in self.o.taken}:
            tell(self, "Choose another name", f"Another export in the queue will be saved as “{target.name}”.",
                 f"“{targets.free(target, self.o.taken).name}” is free.", QMessageBox.Icon.Warning)
            return
        self.replace = False
        if target.exists():
            if not ask(self, "Replace file?", f"“{target.name}” already exists.", "Replace it"):
                return
            self.replace = True  # This name, and only because it was asked about.
        self.accept()

    def result_settings(self) -> tuple[str, ExportSettings, bool]:
        return (self.path.text(), ExportSettings(self.codec.currentData().id, self.quality.currentData(),
                                                 self.subtitles.isChecked()), self.clean.isChecked())

    def remember(self) -> dict:
        """What to suggest the next time. The first codec is only what suits this video, so it is not a choice."""
        encoder = self.codec.currentData()
        return {"suffix": self._suffix() if self._suffix() != default_suffix(self.info) else "",
                "encoder": encoder.id if self.codec.currentIndex() and encoder is not KEPT else "",
                "quality": self.quality.currentData() if encoder is not KEPT else self.o.last.get("quality", ""),
                "subtitles": self.subtitles.isChecked() if self.info.subtitles and self.clean.isEnabled()
                else self.o.last.get("subtitles", True)}


def reveal(path: str) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))
