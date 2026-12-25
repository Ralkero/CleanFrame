"""The main window's layout. Builds widgets and nothing else; ``window.py`` gives them behaviour."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QHBoxLayout,
    QMainWindow,
    QMenu,
    QProgressBar,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .panel import Panel
from .timeline import Timeline
from .viewport import CLEANED, ORIGINAL, SPLIT, Viewport
from .widgets import button, label, size_window, tool

TOOLS = (("brush", "Brush", "B"), ("eraser", "Eraser", "E"), ("rect", "Rectangle", "R"),
         ("polygon", "Polygon", "G"), ("pan", "Move picture", "H"))


def _slider(low: int, high: int, value: int, width: int, name: str, tip: str) -> QSlider:
    out = QSlider(Qt.Orientation.Horizontal)
    out.setRange(low, high)
    out.setValue(value)
    out.setMinimumWidth(width // 2)
    out.setMaximumWidth(width)
    out.setAccessibleName(name)
    out.setToolTip(tip)
    return out


class Chrome(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("CleanFrame")
        size_window(self, (1360, 860), (1120, 640))
        self.setAcceptDrops(True)
        self.viewport = Viewport()
        self.timeline = Timeline()
        self.panel = Panel()
        self.pages = QStackedWidget()
        self.setCentralWidget(self.pages)
        self.pages.addWidget(self._welcome())
        self.pages.addWidget(self._editor())

    def _welcome(self) -> QWidget:
        page = QWidget()
        box = QVBoxLayout(page)
        box.addStretch()
        art = label()
        art.setPixmap(theme.app_icon().pixmap(72, 72))
        self.hero = label("Drop a video here", "hero")
        hint = label("Paint over something you don't want, and CleanFrame rebuilds what was behind it.\n"
                     "Everything runs on this computer.", "muted")
        for w in (art, self.hero, hint):
            w.setAlignment(Qt.AlignmentFlag.AlignCenter)
            box.addWidget(w)
            box.addSpacing(8)
        self.open_big = button("Open video…", "Choose a video file (Ctrl+O)", "primary")
        self.open_big.setFixedWidth(180)
        box.addWidget(self.open_big, alignment=Qt.AlignmentFlag.AlignCenter)
        box.addSpacing(12)
        self.loading = QProgressBar()
        self.loading.setRange(0, 0)
        self.loading.setFixedWidth(240)
        self.loading.hide()
        box.addWidget(self.loading, alignment=Qt.AlignmentFlag.AlignCenter)
        self.recover_button = button("Recover unsaved work…", "Paint and settings from a session that was not saved")
        self.recover_button.hide()
        box.addWidget(self.recover_button, alignment=Qt.AlignmentFlag.AlignCenter)
        box.addStretch()
        self.welcome_more = button("More", "Setup, updates, storage and help")
        box.addWidget(self.welcome_more, alignment=Qt.AlignmentFlag.AlignCenter)
        box.addSpacing(8)
        self.hardware = label("Checking your graphics card…", "muted")
        self.hardware.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.addWidget(self.hardware)
        self.setup_button = button("Set up AI…", "Choose and install what the better quality settings need")
        self.setup_button.hide()
        box.addWidget(self.setup_button, alignment=Qt.AlignmentFlag.AlignCenter)
        self.update_button = button("", "See what is new", "flat")
        self.update_button.hide()
        box.addWidget(self.update_button, alignment=Qt.AlignmentFlag.AlignCenter)
        return page

    def _editor(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._top())
        outer.addWidget(self._banner())
        middle = QHBoxLayout()
        middle.setSpacing(0)
        left = QVBoxLayout()
        left.setSpacing(0)
        left.addWidget(self._tools())
        left.addWidget(self.viewport, 1)
        left.addWidget(self._progress_row())
        left.addWidget(self._transport())
        middle.addLayout(left, 1)
        middle.addWidget(self.panel)
        outer.addLayout(middle, 1)
        return page

    def _top(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("bar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(12, 8, 12, 8)
        self.open_button = button("Open", "Open a video or project (Ctrl+O)", icon="open")
        self.save_button = button("Save project", "Save your paint and settings to continue later (Ctrl+S)")
        self.title = label("", "title")
        self.models_button = button("AI components", "Install, test or remove AI engines and models")
        self.export_button = button("Export", "Save the cleaned video (Ctrl+E)", "primary")
        row.addWidget(self.open_button)
        row.addWidget(self.save_button)
        row.addSpacing(12)
        row.addWidget(self.title, 1)
        self.chip = label("", "muted")
        row.addWidget(self.chip)
        row.addSpacing(8)
        row.addWidget(self.models_button)
        self.more_button = button("More", "Storage, setup, updates, masks as pictures, shortcuts and help")
        self.more_menu = QMenu(self)
        self.more_button.setMenu(self.more_menu)
        self.welcome_more.setMenu(self.more_menu)
        row.addWidget(self.more_button)
        row.addWidget(self.export_button)
        return bar

    def _banner(self) -> QWidget:
        self.banner = QWidget()
        self.banner.setObjectName("banner")
        self.banner.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        row = QHBoxLayout(self.banner)
        self.banner_text = label("", "", True)
        close = button("Dismiss", name="flat")
        close.clicked.connect(self.banner.hide)
        row.addWidget(self.banner_text, 1)
        row.addWidget(close)
        self.banner.hide()
        return self.banner

    def _tools(self) -> QWidget:
        bar = QWidget()
        row = QHBoxLayout(bar)
        row.setContentsMargins(12, 6, 12, 6)
        group = QButtonGroup(self)
        self.tool_buttons = {}
        for name, text, key in TOOLS:
            b = tool(name, text, f"{text} ({key})", True)
            b.toggled.connect(lambda on, n=name: self.viewport.set_tool(n) if on else None)
            group.addButton(b)
            self.tool_buttons[name] = b
            row.addWidget(b)
        self.tool_buttons["brush"].setChecked(True)
        row.addSpacing(8)
        row.addWidget(label("Size", "muted"))
        self.brush = _slider(1, 600, 40, 120, "Brush size", "Brush size ([ and ], or Shift + mouse wheel)")
        row.addWidget(self.brush)
        row.addSpacing(8)
        self.undo_button = tool("undo", "Undo", "Undo (Ctrl+Z)")
        self.redo_button = tool("redo", "Redo", "Redo (Ctrl+Shift+Z)")
        row.addWidget(self.undo_button)
        row.addWidget(self.redo_button)
        row.addStretch()
        self.show_mask = tool("eye", "Show paint", "Show or hide the paint (M)", True)
        self.show_mask.setChecked(True)
        self.opacity = _slider(10, 100, 50, 80, "Paint opacity", "How strongly the paint is shown")
        row.addWidget(self.show_mask)
        row.addWidget(self.opacity)
        row.addSpacing(8)
        self.compare = QComboBox()
        self.compare.setMinimumWidth(120)
        self.compare.setAccessibleName("Before and after")
        self.compare.setToolTip("How to show finished previews (C switches)")
        for text, mode in (("Cleaned", CLEANED), ("Original", ORIGINAL), ("Compare slider", SPLIT)):
            self.compare.addItem(text, mode)
        row.addWidget(self.compare)
        row.addSpacing(8)
        self.zoom = button("100%", "Click for full size, one video pixel per screen pixel (1)", "flat")
        self.zoom.setMinimumWidth(52)
        self.fit = tool("fit", "Fit", "Fit the picture to the window (F)")
        row.addWidget(self.zoom)
        row.addWidget(self.fit)
        return bar

    def _progress_row(self) -> QWidget:
        self.progress_bar = QWidget()
        self.progress_bar.setObjectName("bar")
        self.progress_bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        row = QHBoxLayout(self.progress_bar)
        row.setContentsMargins(16, 3, 16, 3)
        self.progress_text = label("")
        self.progress_text.setMinimumWidth(300)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.pause_button = button("Pause", "Pause at the next step and leave the GPU idle")
        self.cancel_button = button("Cancel", "Stop. Finished work is kept, so starting again continues from there.")
        row.addWidget(self.progress_text)
        row.addWidget(self.progress, 1)
        row.addWidget(self.pause_button)
        row.addWidget(self.cancel_button)
        # Its place stays free, or the picture would jump whenever a job starts or ends.
        policy = self.progress_bar.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.progress_bar.setSizePolicy(policy)
        self.progress_bar.hide()
        return self.progress_bar

    def _transport(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("bar")
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        box = QVBoxLayout(bar)
        box.setContentsMargins(4, 2, 4, 8)
        box.setSpacing(2)
        box.addWidget(self.timeline)
        row = QHBoxLayout()
        row.setContentsMargins(12, 0, 12, 0)
        self.back = tool("back", "Previous frame", "Previous frame (Left arrow; Shift for one second)")
        self.play_button = tool("play", "Play", "Play or pause (Space)")
        self.forward = tool("forward", "Next frame", "Next frame (Right arrow; Shift for one second)")
        self.speed = QComboBox()
        self.speed.setAccessibleName("Playback speed")
        self.speed.setToolTip("Playback speed")
        for s in (0.25, 0.5, 1.0, 1.5, 2.0):
            self.speed.addItem(f"{s:g}×", s)
        self.speed.setCurrentIndex(2)
        self.time = label("")
        self.time.setMinimumWidth(210)
        self.status = label("", "muted")
        self.status.setMinimumWidth(1)
        for w in (self.back, self.play_button, self.forward, self.speed):
            row.addWidget(w)
        row.addSpacing(12)
        row.addWidget(self.time)
        row.addSpacing(16)
        row.addWidget(self.status, 1)
        self.coverage_of = QComboBox()
        self.coverage_of.setAccessibleName("What the coverage bar shows")
        self.coverage_of.setToolTip("Which areas the bar under the timeline is about.\nTall green: finished. Dotted "
                                    "yellow: some areas are missing. Thin grey: not rendered.\nStriped blue: being "
                                    "rendered. Crossed red: failed.")
        self.coverage_of.addItem("Coverage: all areas", "all")
        self.coverage_of.addItem("Coverage: this area", "one")
        row.addWidget(self.coverage_of)
        box.addLayout(row)
        return bar
