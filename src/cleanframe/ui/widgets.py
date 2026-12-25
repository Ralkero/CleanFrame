"""Small shared widgets."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QLabel,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import theme


def label(text: str = "", name: str = "", wrap: bool = False) -> QLabel:
    out = QLabel(text)
    out.setObjectName(name)
    out.setWordWrap(wrap)
    return out


def size_window(window: QWidget, size: tuple[int, int], least: tuple[int, int]) -> None:
    """The size to open with, never more than the screen has left beside the task bar. Large scaling makes that little:
    a 1080p laptop at 150% has 1280 by 672."""
    room = (window.parentWidget() or window).screen().availableGeometry().size()
    width, height = room.width() - 16, room.height() - 40  # For the frame and the title.
    window.setMinimumSize(min(least[0], width), min(least[1], height))
    window.resize(min(size[0], width), min(size[1], height))


def set_quietly(control: QAbstractButton, on: bool) -> None:
    """Show a state without reporting it as a choice of the user. Toggles listen to ``toggled`` rather than ``clicked``,
    because screen readers and other assistive tools change them without a click."""
    before = control.blockSignals(True)
    control.setChecked(on)
    control.blockSignals(before)
    control.update()


def link(text: str, url: str) -> str:
    """For a label with ``setOpenExternalLinks``."""
    return f'<a href="{url}" style="color:{theme.LINK}">{text}</a>'


def button(text: str, tip: str = "", name: str = "", icon: str = "") -> QPushButton:
    out = QPushButton(text)
    out.setObjectName(name)
    out.setToolTip(tip)
    if icon:
        out.setIcon(theme.icon(icon))
    return out


def tool(icon: str, text: str, tip: str, checkable: bool = False) -> QToolButton:
    out = QToolButton()
    out.setObjectName("flat")
    out.setIcon(theme.icon(icon))
    out.setIconSize(QSize(20, 20))
    out.setAccessibleName(text)
    out.setToolTip(tip)
    out.setCheckable(checkable)
    return out


def line() -> QFrame:
    out = QFrame()
    out.setFixedHeight(1)
    out.setStyleSheet(f"background: {theme.LINE};")
    return out


class Expander(QWidget):
    """A heading that shows or hides the controls under it."""

    def __init__(self, title: str) -> None:
        super().__init__()
        self.head = QToolButton()
        self.head.setObjectName("flat")
        self.head.setText(title)
        self.head.setCheckable(True)
        self.head.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.head.setArrowType(Qt.ArrowType.RightArrow)
        self.head.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.body = QWidget()
        self.body.hide()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.head)
        box.addWidget(self.body)
        self.head.toggled.connect(self._toggle)

    def _toggle(self, on: bool) -> None:
        self.body.setVisible(on)
        self.head.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
