"""The right-hand panel: what, when, how good, then preview."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..backends.registry import PRESETS
from ..masks import MaskDocument, RefineSettings
from ..media import FrameIndex
from ..project import ProcessSettings
from .timeline import clock
from .widgets import Expander, button, label, line, tool


class Panel(QScrollArea):
    area_selected = Signal(int)
    area_toggled = Signal(int, bool)
    area_renamed = Signal(int, str)
    add_area = Signal()
    copy_area = Signal()
    delete_area = Signal()
    clear_area = Signal()
    set_start = Signal()
    set_stop = Signal()
    whole_video = Signal()
    settings_changed = Signal()
    preview_frame = Signal()
    preview_clip = Signal()
    open_models = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setFixedWidth(316)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._quiet = False
        body = QWidget()
        body.setObjectName("panel")
        self.setWidget(body)
        box = QVBoxLayout(body)
        box.setContentsMargins(16, 16, 16, 16)
        box.setSpacing(10)

        box.addWidget(label("1. What to remove", "heading"))
        box.addWidget(label("Paint over it on the picture. Cover all of it, including any outline or shadow.",
                            "muted", True))
        self.areas = QListWidget()
        self.areas.setFixedHeight(92)
        self.areas.setAccessibleName("Removal areas")
        self.areas.currentRowChanged.connect(lambda r: self._emit(self.area_selected, r) if r >= 0 else None)
        self.areas.itemChanged.connect(self._item_changed)
        box.addWidget(self.areas)
        row = QHBoxLayout()
        for icon, text, tip, signal in (
            ("plus", "Add area", "Add another area with its own time range", self.add_area),
            ("copy", "Duplicate area", "Duplicate this area", self.copy_area),
            ("trash", "Delete area", "Delete this area", self.delete_area),
        ):
            b = tool(icon, text, tip)
            b.clicked.connect(signal)
            row.addWidget(b)
        row.addStretch()
        clear = button("Clear paint", "Remove all paint from this area (Delete)", "flat")
        clear.clicked.connect(self.clear_area)
        row.addWidget(clear)
        box.addLayout(row)
        box.addWidget(line())

        box.addWidget(label("2. When it appears", "heading"))
        self.range = label("", "muted")
        box.addWidget(self.range)
        row = QHBoxLayout()
        a = button("Starts here", "Begin removal at the current frame (I)")
        b = button("Ends here", "End removal at the current frame (O)")
        c = button("Whole video", "Remove it from start to finish")
        for w, signal in ((a, self.set_start), (b, self.set_stop), (c, self.whole_video)):
            w.setStyleSheet("padding: 6px 8px;")
            w.clicked.connect(signal)
            row.addWidget(w)
        box.addLayout(row)
        box.addWidget(line())

        box.addWidget(label("3. Quality", "heading"))
        self.preset = QComboBox()
        self.preset.setAccessibleName("Quality")
        for p in PRESETS:
            self.preset.addItem(p.label, p.backend)
        self.preset.currentIndexChanged.connect(self._changed)
        box.addWidget(self.preset)
        self.summary = label("", "muted", True)
        box.addWidget(self.summary)
        self.missing = button("Install the AI model…", "This quality needs a model that is not installed yet")
        self.missing.clicked.connect(self.open_models)
        self.missing.hide()
        box.addWidget(self.missing)

        advanced = Expander("Advanced")
        form = QFormLayout(advanced.body)
        form.setContentsMargins(6, 4, 0, 4)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        self.expand = self._spin(-20, 80, " px", "Grow (or shrink) the painted area. Raise this if traces of "
                                                 "outline, glow or shadow remain.")
        self.feather = self._spin(0, 60, " px", "Soften the edge where the repair meets the original picture.")
        self.context = QDoubleSpinBox()
        self.context.setRange(0.5, 4.0)
        self.context.setSingleStep(0.25)
        self.context.setToolTip("How much surrounding picture the AI sees. More can help on complex backgrounds and "
                                "takes longer.")
        self.window = self._spin(0, 200, " frames", "How many frames the AI studies together. 0 chooses for you.")
        self.window.setSpecialValueText("Automatic")
        self.vram = QDoubleSpinBox()
        self.vram.setRange(0, 128)
        self.vram.setSuffix(" GB")
        self.vram.setDecimals(1)
        self.vram.setSpecialValueText("Automatic")
        self.vram.setToolTip("Most graphics memory to use. Lower it if other programs need the GPU.")
        self.device = QComboBox()
        for text, value in (("Automatic", "auto"), ("Graphics card", "cuda"), ("Processor (slow)", "cpu")):
            self.device.addItem(text, value)
        self.device.setToolTip("Where the AI runs. Use the processor only for troubleshooting.")
        self.length = QDoubleSpinBox()
        self.length.setRange(0.5, 30)
        self.length.setValue(2.0)
        self.length.setSuffix(" s")
        self.length.setToolTip("Length of a clip preview.")
        for text, w in (("Expand area", self.expand), ("Soften edge", self.feather), ("Surroundings", self.context),
                        ("Frames at once", self.window), ("Memory limit", self.vram), ("Run on", self.device),
                        ("Preview length", self.length)):
            w.setAccessibleName(text)
            if isinstance(w, QAbstractSpinBox):
                w.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)  # Type, scroll or use the arrow keys.
            form.addRow(text, w)
        for w in (self.expand, self.feather, self.context, self.window, self.vram):
            w.setKeyboardTracking(False)
            w.valueChanged.connect(self._changed)
        self.device.currentIndexChanged.connect(self._changed)
        box.addWidget(advanced)
        box.addWidget(line())

        box.addWidget(label("4. Check it", "heading"))
        self.clip = button("Preview clip", "Clean a short clip around the playhead (P)", "primary")
        self.clip.clicked.connect(self.preview_clip)
        self.frame = button("Check this frame", "Clean only the current frame. Quick, but it cannot show flicker.")
        self.frame.clicked.connect(self.preview_frame)
        box.addWidget(self.clip)
        box.addWidget(self.frame)
        self.status = label("", "muted", True)
        box.addWidget(self.status)
        box.addStretch()

    @staticmethod
    def _spin(low: int, high: int, suffix: str, tip: str) -> QSpinBox:
        out = QSpinBox()
        out.setRange(low, high)
        out.setSuffix(suffix)
        out.setToolTip(tip)
        return out

    def _emit(self, signal, *args) -> None:
        if not self._quiet:
            signal.emit(*args)

    def _changed(self, *_args) -> None:
        self.summary.setText(PRESETS[self.preset.currentIndex()].summary)
        self._emit(self.settings_changed)

    def _item_changed(self, item: QListWidgetItem) -> None:
        row = self.areas.row(item)
        self._emit(self.area_toggled, row, item.checkState() == Qt.CheckState.Checked)
        self._emit(self.area_renamed, row, item.text())

    # -- showing state
    def show_document(self, doc: MaskDocument, index: FrameIndex) -> None:
        self._quiet = True
        self.areas.clear()
        for layer in doc.layers:
            item = QListWidgetItem(layer.name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEditable)
            item.setCheckState(Qt.CheckState.Checked if layer.enabled else Qt.CheckState.Unchecked)
            item.setToolTip("Untick to leave this area alone. Double-click to rename.")
            self.areas.addItem(item)
        self.areas.setCurrentRow(doc.current)
        self._quiet = False
        self.show_range(doc, index)

    def show_range(self, doc: MaskDocument, index: FrameIndex) -> None:
        layer = doc.layer
        if layer.start == 0 and layer.stop == len(index):
            self.range.setText(f"Whole video ({clock(index.duration)})")
        else:
            self.range.setText(f"{clock(index.time(layer.start))} to {clock(index.time(layer.stop))}  "
                               f"({layer.stop - layer.start} frames)")

    def show_settings(self, process: ProcessSettings, refine: RefineSettings) -> None:
        self._quiet = True
        self.preset.setCurrentIndex(max(0, self.preset.findData(process.backend)))
        self.expand.setValue(refine.expand)
        self.feather.setValue(refine.feather)
        self.context.setValue(process.context)
        self.window.setValue(process.window)
        self.vram.setValue(process.vram_limit_gb)
        self.device.setCurrentIndex(max(0, self.device.findData(process.device)))
        self._changed()
        self._quiet = False

    def settings(self) -> tuple[ProcessSettings, RefineSettings]:
        window = self.window.value()
        return (
            ProcessSettings(backend=self.preset.currentData(), device=self.device.currentData(),
                            context=self.context.value(), window=max(12, window) if window else 0,
                            vram_limit_gb=self.vram.value()),
            RefineSettings(self.expand.value(), self.feather.value()),
        )
