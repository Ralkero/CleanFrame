"""Colours, stylesheet and icons."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

BACK = "#15171b"
PANEL = "#1d2025"
RAISED = "#272b32"
LINE = "#343a43"
TEXT = "#e7eaee"
MUTED = "#9aa3af"
ACCENT = "#4c9bf5"
LINK = "#6aaef8"
ACCENT_HOVER = "#6aaef8"
MASK = (255, 64, 92)
MASK_OTHER = (255, 176, 64)
GOOD = "#4fc38a"
WARN = "#f0b44c"

TICK = (Path(__file__).parent / "check.svg").as_posix()
STYLE = f"""
* {{ font-size: 13px; color: {TEXT}; }}
QMainWindow, QDialog, QMessageBox {{ background: {BACK}; }}
#panel {{ background: {PANEL}; }}
#bar {{ background: {PANEL}; }}
#title {{ font-size: 14px; font-weight: 600; }}
#heading {{ font-size: 13px; font-weight: 600; }}
#muted {{ color: {MUTED}; }}
#hero {{ font-size: 24px; font-weight: 600; }}
#banner {{ background: #2b3340; border-radius: 6px; }}
#warning {{ color: {WARN}; }}
QToolTip {{ background: {RAISED}; color: {TEXT}; border: 1px solid {LINE}; padding: 5px; }}
QPushButton, QToolButton {{ background: {RAISED}; border: 1px solid {LINE}; border-radius: 6px; padding: 6px 12px; }}
QToolButton {{ padding: 6px; }}
QPushButton:hover, QToolButton:hover {{ background: #313742; }}
QPushButton:pressed, QToolButton:pressed {{ background: #22262c; }}
QPushButton:disabled, QToolButton:disabled {{ color: #69717c; background: #20242a; border-color: #2a2f37; }}
QPushButton:focus, QToolButton:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QListWidget:focus,
QLineEdit:focus {{ border: 1px solid {ACCENT}; }}
QPushButton#primary {{ background: {ACCENT}; border-color: {ACCENT}; color: #08131f; font-weight: 600; }}
QPushButton#primary:hover {{ background: {ACCENT_HOVER}; }}
QPushButton#primary:disabled {{ background: #2c3b4d; border-color: #2c3b4d; color: #7f8b99; }}
QToolButton:checked {{ background: #24405f; border-color: {ACCENT}; }}
QToolButton#flat, QPushButton#flat {{ background: transparent; border-color: transparent; }}
QToolButton#flat:hover, QPushButton#flat:hover {{ background: {RAISED}; }}
QToolButton#flat:checked {{ background: #24405f; }}
QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {{ background: {RAISED}; border: 1px solid {LINE};
  border-radius: 6px; padding: 5px 8px; min-height: 18px; }}
QComboBox QAbstractItemView {{ background: {RAISED}; border: 1px solid {LINE}; selection-background-color: #24405f; }}
QListWidget {{ background: {BACK}; border: 1px solid {LINE}; border-radius: 6px; outline: 0; }}
QListWidget::item {{ padding: 0; }}
QCheckBox::indicator {{ width: 15px; height: 15px; border: 1px solid {MUTED}; border-radius: 3px; background: {BACK}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: url("{TICK}"); }}
QMenu {{ background: {RAISED}; border: 1px solid {LINE}; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; }}
QMenu::item:selected {{ background: #24405f; }}
QMenu::item:disabled {{ color: #69717c; }}
QMenu::separator {{ height: 1px; background: {LINE}; margin: 4px 8px; }}
QListWidget::item:selected {{ background: #24405f; }}
QRadioButton::indicator {{ width: 13px; height: 13px; border: 1px solid {MUTED}; border-radius: 7px;
  background: {BACK}; }}
QRadioButton::indicator:checked {{ width: 7px; height: 7px; background: {BACK}; border: 4px solid {ACCENT}; }}
QRadioButton:disabled, QCheckBox:disabled {{ color: {MUTED}; }}
QRadioButton::indicator:disabled {{ border-color: {LINE}; }}
QTextBrowser {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 6px; padding: 6px; }}
QTabWidget::pane {{ border: 0; }}
QTabBar::tab {{ background: transparent; padding: 8px 14px; border-bottom: 2px solid transparent; color: {MUTED}; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; }}
#card {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 8px; }}
#good {{ color: {GOOD}; }}
QScrollArea {{ border: 0; background: {PANEL}; }}
QStackedWidget > QScrollArea {{ background: {BACK}; }}
QSlider::groove:horizontal {{ height: 4px; background: {LINE}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; background: {TEXT}; }}
QProgressBar {{ background: {LINE}; border: 0; border-radius: 3px; height: 6px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: {LINE}; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
"""

_ICONS = {
    "brush": '<path d="M9 11 18.5 1.5a2 2 0 0 1 3 3L12 14"/><path d="M9 11a4 4 0 0 0-4 4c0 2-1.500 3-3 3 '
             '1.500 2 3.500 3 5.500 3A4.500 4.500 0 0 0 12 16.500V14z"/>',
    "eraser": '<path d="m7 21-4.300-4.300a2 2 0 0 1 0-2.800L13.500 3a2 2 0 0 1 2.800 0l5 5a2 2 0 0 1 0 2.800L11 21z"/>'
              '<path d="M22 21H7M7.500 9l8 8"/>',
    "rect": '<rect x="3" y="5" width="18" height="14" rx="1"/>',
    "polygon": '<path d="M12 3 21 9.500 17.500 20h-11L3 9.500z"/>',
    "pan": '<path d="M12 2v20M2 12h20M12 2 9 5M12 2l3 3M12 22l-3-3M12 22l3-3M2 12l3-3M2 12l3 3M22 12l-3-3M22 12l-3 3"/>',  # noqa: E501
    "undo": '<path d="M4 9h11a5 5 0 0 1 0 10h-3"/><path d="M8 5 4 9l4 4"/>',
    "redo": '<path d="M20 9H9a5 5 0 0 0 0 10h3"/><path d="m16 5 4 4-4 4"/>',
    "play": '<path d="M7 4v16l13-8z" fill="{c}"/>',
    "pause": '<path d="M7 4h3v16H7zM14 4h3v16h-3z" fill="{c}"/>',
    "back": '<path d="M16 5 8 12l8 7zM6 5v14" fill="{c}"/>',
    "forward": '<path d="m8 5 8 7-8 7zM18 5v14" fill="{c}"/>',
    "eye": '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    "eye_off": '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z" opacity=".45"/><path d="M4 20 20 4"/>',
    "lock": '<rect x="5" y="11" width="14" height="9" rx="1.500" fill="{c}"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    "unlock": '<rect x="5" y="11" width="14" height="9" rx="1.500" opacity=".6"/><path d="M8 11V7a4 4 0 0 1 7.500-2" opacity=".6"/>',  # noqa: E501
    "more": '<circle cx="5" cy="12" r="1.500" fill="{c}"/><circle cx="12" cy="12" r="1.500" fill="{c}"/><circle cx="19" cy="12" r="1.500" fill="{c}"/>',  # noqa: E501
    "compare": '<rect x="3" y="4" width="18" height="16" rx="1"/><path d="M12 2v20"/><path d="M12 4h9v16h-9z" fill="{c}"/>',  # noqa: E501
    "fit": '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "copy": '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M4 16V6a2 2 0 0 1 2-2h10"/>',
    "trash": '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
    "open": '<path d="M3 19V5h6l2 3h10v11z"/>',
    "film": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M8 4v16M16 4v16M3 9h5M3 15h5M16 9h5M16 15h5"/>',
}


def pixmap(name: str, size: int, colour: str = TEXT, ratio: float = 2.0) -> QPixmap:
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{colour}" '
           f'stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round">'
           f'{_ICONS[name].replace("{c}", colour)}</svg>')
    image = QPixmap(round(size * ratio), round(size * ratio))
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    QSvgRenderer(QByteArray(svg.encode())).render(painter, QRectF(image.rect()))
    painter.end()
    image.setDevicePixelRatio(ratio)
    return image


def app_icon() -> QIcon:
    result, svg = QIcon(), QSvgRenderer(str(Path(__file__).parent / "app.svg"))
    for size in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        image = QPixmap(size, size)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        svg.render(painter, QRectF(0, 0, size, size))
        painter.end()
        result.addPixmap(image)
    return result


def icon(name: str) -> QIcon:
    result = QIcon(pixmap(name, 20))
    result.addPixmap(pixmap(name, 20, "#69717c"), QIcon.Mode.Disabled)
    return result


def apply(app: QApplication, colours: dict[str, str] | None = None) -> None:
    """``colours`` replaces some of these, so that the dialogs fit the new window too."""
    swap = colours or {}
    app.setStyle("Fusion")
    palette = QPalette()
    for role, colour in ((QPalette.ColorRole.Window, BACK), (QPalette.ColorRole.Base, RAISED),
                         (QPalette.ColorRole.Text, TEXT), (QPalette.ColorRole.WindowText, TEXT),
                         (QPalette.ColorRole.Button, RAISED), (QPalette.ColorRole.ButtonText, TEXT),
                         (QPalette.ColorRole.Highlight, ACCENT), (QPalette.ColorRole.PlaceholderText, MUTED),
                         (QPalette.ColorRole.Link, LINK)):
        palette.setColor(role, QColor(swap.get(colour, colour)))
    app.setPalette(palette)
    style = STYLE
    for old, new in swap.items():
        style = style.replace(old, new)
    app.setStyleSheet(style)
