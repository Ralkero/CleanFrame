"""The right-hand panel: what, when, how good, then preview."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QScrollArea,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..backends.registry import PRESETS
from ..masks import AreaSettings, MaskDocument
from ..media import FrameIndex
from ..project import ProcessSettings
from . import theme
from .timeline import clock
from .widgets import Expander, button, label, line, set_quietly, tool

STATES = {  # Shown next to each area: symbol, colour, word. The symbols differ for people who cannot rely on colour.
    "off": ("–", theme.MUTED, "Off"),
    "empty": ("○", theme.MUTED, "No paint"),
    "none": ("○", theme.MUTED, "Not rendered"),
    "changed": ("△", theme.WARN, "Modified"),
    "part": ("◐", theme.WARN, "Partly"),
    "busy": ("▶", theme.ACCENT, "Rendering"),
    "done": ("●", theme.GOOD, "Rendered"),
    "damaged": ("✕", "#ef5b5b", "Damaged"),
    "error": ("✕", "#ef5b5b", "Failed"),
}


class AreaRow(QWidget):
    """One removal area in the list."""

    toggled, shown, locked, renamed = Signal(bool), Signal(bool), Signal(bool), Signal(str)

    def __init__(self, item: QListWidgetItem) -> None:
        super().__init__()
        self.item = item
        row = QHBoxLayout(self)
        row.setContentsMargins(6, 2, 4, 2)
        row.setSpacing(4)
        self.on = QCheckBox()
        self.on.setToolTip("Untick to leave this area alone in previews and exports. Its results are kept.")
        self.on.toggled.connect(self.toggled)
        self.name = label()
        self.edit = QLineEdit()
        self.edit.hide()
        self.edit.setMaxLength(60)
        self.edit.editingFinished.connect(self._renamed)
        self.state = label()
        self.eye = tool("eye", "Show", "", True)
        self.eye.toggled.connect(self.shown)
        self.lock = tool("unlock", "Lock", "", True)
        self.lock.toggled.connect(self.locked)
        for b in (self.eye, self.lock):
            b.setIconSize(QSize(15, 15))
            b.setStyleSheet("padding: 3px; background: transparent; border: 0;")
        row.addWidget(self.on)
        row.addWidget(self.name, 1)
        row.addWidget(self.edit, 1)
        row.addWidget(self.state)
        row.addWidget(self.eye)
        row.addWidget(self.lock)

    def show_layer(self, layer) -> None:
        set_quietly(self.on, layer.enabled)
        self.on.setAccessibleName(f"Remove {layer.name}")
        self.name.setText(self.name.fontMetrics().elidedText(layer.name, Qt.TextElideMode.ElideRight, 98))
        self.full = layer.name
        set_quietly(self.eye, layer.visible)
        self.eye.setIcon(theme.icon("eye" if layer.visible else "eye_off"))
        self.eye.setToolTip("Shown in the viewer. Click to hide it here; it is still exported." if layer.visible else
                            "Hidden in the viewer, but still exported. Click to show it.")
        set_quietly(self.lock, layer.locked)
        self.lock.setIcon(theme.icon("lock" if layer.locked else "unlock"))
        self.lock.setToolTip("Locked: paint, times and settings cannot change, and its results are kept. Click to "
                             "unlock." if layer.locked else "Click to lock this area and keep its results as they are.")

    def show_state(self, state: str, tip: str) -> None:
        symbol, colour, word = STATES[state]
        self.state.setText(f"{symbol} {word}")
        self.state.setStyleSheet(f"color: {colour}; font-size: 11px;")
        self.item.setData(Qt.ItemDataRole.AccessibleTextRole, f"{self.full}, {word}")  # For screen readers.
        self.setToolTip(tip)

    def rename(self) -> None:
        self.name.hide()
        self.edit.setText(self.full)
        self.edit.show()
        self.edit.setFocus()
        self.edit.selectAll()

    def _renamed(self) -> None:
        if self.edit.isVisible():
            self.edit.hide()
            self.name.show()
            self.renamed.emit(self.edit.text().strip())

    def mouseDoubleClickEvent(self, _event) -> None:
        self.rename()


class Panel(QWidget):
    """The steps scroll on a low screen; the buttons that start the work always stay in view."""

    area_selected = Signal(int)
    area_toggled = Signal(int, bool)
    area_shown = Signal(int, bool)
    area_locked = Signal(int, bool)
    area_renamed = Signal(int, str)
    add_area = Signal()
    copy_area = Signal()
    delete_area = Signal()
    clear_area = Signal()
    set_start = Signal()
    set_stop = Signal()
    whole_video = Signal()
    settings_changed = Signal()
    limits_changed = Signal()
    own_settings = Signal(bool)
    preview_frame = Signal()
    preview_clip = Signal()
    open_models = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setFixedWidth(316)
        self.setObjectName("panel")
        self._quiet = False
        steps = QScrollArea()
        steps.setWidgetResizable(True)
        steps.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body, foot = QWidget(), QWidget()
        for part in (body, foot):
            part.setObjectName("panel")
        steps.setWidget(body)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(steps, 1)
        outer.addWidget(line())
        outer.addWidget(foot)
        box = QVBoxLayout(body)
        box.setContentsMargins(16, 16, 16, 16)
        box.setSpacing(10)

        box.addWidget(label("1. What to remove", "heading"))
        box.addWidget(label("Paint over it on the picture. Cover all of it, including any outline or shadow.",
                            "muted", True))
        self.areas = QListWidget()
        self.areas.setFixedHeight(124)
        self.areas.setAccessibleName("Removal areas")
        self.areas.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.areas.currentRowChanged.connect(lambda r: self._emit(self.area_selected, r) if r >= 0 else None)
        box.addWidget(self.areas)
        self.about = label("", "muted", True)
        box.addWidget(self.about)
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
        self.clear = button("Clear paint", "Remove all paint from this area (Delete)", "flat")
        self.clear.clicked.connect(self.clear_area)
        row.addWidget(self.clear)
        self.more = tool("more", "More for this area", "More for this area")
        self.more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.more.setStyleSheet("QToolButton::menu-indicator { image: none; }")
        self.area_menu = QMenu(self)
        self.more.setMenu(self.area_menu)
        row.addWidget(self.more)
        box.addLayout(row)
        box.addWidget(line())

        box.addWidget(label("2. When it appears", "heading"))
        self.range = label("", "muted")
        box.addWidget(self.range)
        row = QHBoxLayout()
        self.range_buttons = []
        a = button("Starts here", "Begin removal at the current frame (I)")
        b = button("Ends here", "End removal at the current frame (O)")
        c = button("Whole video", "Remove it from start to finish")
        for w, signal in ((a, self.set_start), (b, self.set_stop), (c, self.whole_video)):
            w.setStyleSheet("padding: 6px 8px;")
            w.clicked.connect(signal)
            self.range_buttons.append(w)
            row.addWidget(w)
        box.addLayout(row)
        box.addWidget(line())

        box.addWidget(label("3. Quality", "heading"))
        self.own = QCheckBox("Own settings for this area")
        self.own.setToolTip("On: the settings below belong to the selected area only.\n"
                            "Off: it follows the project's defaults, which are shared by all such areas.")
        self.own.toggled.connect(self.own_settings)
        box.addWidget(self.own)
        self.scope = label("", "muted", True)
        box.addWidget(self.scope)
        self.preset = QComboBox()
        self.preset.setAccessibleName("Quality")
        for p in PRESETS:
            self.preset.addItem(p.label, p.backend)
        self.preset.currentIndexChanged.connect(self._changed)
        box.addWidget(self.preset)
        self.summary = label("", "muted", True)
        box.addWidget(self.summary)
        self.missing = button("Set up AI for this…", "This quality needs parts that are not installed yet")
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
        self.vram.setToolTip(self.vram.toolTip() + " This is for all areas, and changing it keeps finished results.")
        for w in (self.expand, self.feather, self.context, self.window, self.vram):
            w.setKeyboardTracking(False)
        for w in (self.expand, self.feather, self.context, self.window):
            w.valueChanged.connect(self._changed)
        self.vram.valueChanged.connect(lambda _v: self._emit(self.limits_changed))
        self.device.currentIndexChanged.connect(lambda _i: self._emit(self.limits_changed))
        box.addWidget(advanced)
        box.addStretch()

        box = QVBoxLayout(foot)
        box.setContentsMargins(16, 12, 16, 12)
        box.setSpacing(8)

        box.addWidget(label("4. Check it", "heading"))
        self.clip = button("Preview clip", "Clean a short clip around the playhead (P). Only what is new or changed is "
                                           "rendered; everything finished is reused.", "primary")
        self.clip.clicked.connect(self.preview_clip)
        self.frame = button("Check this frame", "Clean only the current frame. Quick, but it cannot show flicker.")
        self.frame.clicked.connect(self.preview_frame)
        self.clip_more = QToolButton()
        self.clip_more.setText("▾")
        self.clip_more.setAccessibleName("More previews")
        self.clip_more.setToolTip("Preview only some areas, render again, or clear previews")
        self.clip_more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.clip_more.setStyleSheet("QToolButton::menu-indicator { image: none; }")
        self.clip_menu = QMenu(self)
        self.clip_more.setMenu(self.clip_menu)
        row = QHBoxLayout()
        row.setSpacing(4)
        row.addWidget(self.clip, 1)
        row.addWidget(self.clip_more)
        box.addLayout(row)
        box.addWidget(self.frame)
        self.status = label("", "muted", True)
        box.addWidget(self.status)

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

    # -- showing state
    def show_document(self, doc: MaskDocument, index: FrameIndex) -> None:
        self._quiet = True
        if self.areas.count() != len(doc.layers):
            self.areas.clear()
            for n in range(len(doc.layers)):
                item = QListWidgetItem()
                row = AreaRow(item)
                item.setSizeHint(QSize(100, 30))
                self.areas.addItem(item)
                self.areas.setItemWidget(item, row)
                row.toggled.connect(lambda on, n=n: self.area_toggled.emit(n, on))
                row.shown.connect(lambda on, n=n: self.area_shown.emit(n, on))
                row.locked.connect(lambda on, n=n: self.area_locked.emit(n, on))
                row.renamed.connect(lambda name, n=n: self.area_renamed.emit(n, name))
        for n, layer in enumerate(doc.layers):
            self.row(n).show_layer(layer)
        self.areas.setCurrentRow(doc.current)
        self._quiet = False
        self.show_range(doc, index)
        layer = doc.layer
        self.clear.setEnabled(not layer.locked)
        for b in self.range_buttons:
            b.setEnabled(not layer.locked)

    def row(self, n: int) -> AreaRow:
        return self.areas.itemWidget(self.areas.item(n))

    def show_range(self, doc: MaskDocument, index: FrameIndex) -> None:
        layer = doc.layer
        if layer.start == 0 and layer.stop == len(index):
            self.range.setText(f"Whole video ({clock(index.duration)})")
        else:
            self.range.setText(f"{clock(index.time(layer.start))} to {clock(index.time(layer.stop))}  "
                               f"({layer.stop - layer.start} frames)")

    def show_settings(self, doc: MaskDocument) -> None:
        """The settings that apply to the selected area, and what changing them would affect."""
        layer, now = doc.layer, doc.settings_of(doc.layer)
        self._quiet = True
        self.preset.setCurrentIndex(max(0, self.preset.findData(now.backend)))
        self.summary.setText(PRESETS[self.preset.currentIndex()].summary)
        self.expand.setValue(now.expand)
        self.feather.setValue(now.feather)
        self.context.setValue(now.context)
        self.window.setValue(now.window)
        set_quietly(self.own, layer.settings is not None)
        for w in (self.own, self.preset, self.expand, self.feather, self.context, self.window):
            w.setEnabled(not layer.locked)
        self._quiet = False
        sharing = [x.name for x in doc.layers if x.settings is None]
        if layer.locked:
            text = f"“{layer.name}” is locked, so its settings are fixed."
        elif layer.settings is not None:
            text = f"These are used for “{layer.name}” only."
        elif len(sharing) > 1:
            text = f"Project defaults, shared by {len(sharing)} areas. Areas that are already rendered keep theirs."
        else:
            text = "Project defaults, also used for new areas."
        self.scope.setText(text)

    def show_limits(self, process: ProcessSettings) -> None:
        self._quiet = True
        self.vram.setValue(process.vram_limit_gb)
        self.device.setCurrentIndex(max(0, self.device.findData(process.device)))
        self._quiet = False

    def settings(self) -> AreaSettings:
        window = self.window.value()
        return AreaSettings(self.preset.currentData(), self.expand.value(), self.feather.value(), self.context.value(),
                            max(12, window) if window else 0)

    def limits(self) -> dict:
        return {"device": self.device.currentData(), "vram_limit_gb": self.vram.value()}
