"""The top of the strip: which files to list, how, and Open."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QWidget

from .. import design
from ..i18n import tr
from ..winchrome import ui_font

ALL, IMAGES, VIDEOS = "all", "images", "videos"
_FILTERS = ((ALL, tr("All")), (IMAGES, tr("Images")), (VIDEOS, tr("Videos")))
_VIEWS = (("list", tr("List view")), ("grid", tr("Grid view")))
_HEIGHT = 26
_ICON_W = 24
_ON = "background: rgba(255, 255, 255, 0.09); color: #f4f4f5;"
_OFF = "background: transparent; color: #8b9099;"


class StripHeader(QWidget):
    filterPicked = Signal(str)
    viewPicked = Signal(str)

    def __init__(self):
        super().__init__()
        self.setStyleSheet("background: transparent;")
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 9, 8, 4)
        row.setSpacing(0)
        self.filters = {name: _button(label) for name, label in _FILTERS}
        for name, button in self.filters.items():
            button.clicked.connect(lambda checked=False, n=name: self.filterPicked.emit(n))
            # So that a wider font does not cut the word short.
            button.setMinimumWidth(
                QFontMetrics(button.font()).horizontalAdvance(button.text()) + 12
            )
            row.addWidget(button)
        row.addStretch(1)
        self.views = {}
        for name, tip in _VIEWS:
            self.views[name] = button = _icon_button(name, tip)
            button.clicked.connect(lambda checked=False, n=name: self.viewPicked.emit(n))
            row.addWidget(button)
        row.addSpacing(3)
        self.open_button = _icon_button("plus", tr("Open a screenshot or a recording (Ctrl+O)"))
        row.addWidget(self.open_button)
        self.settings_button = _icon_button("cog", tr("Editor settings"))
        row.addWidget(self.settings_button)

    def show_choices(self, filtered: str, view: str) -> None:
        for name, button in self.filters.items():
            _dress(button, name == filtered, "0 6px")
        for name, button in self.views.items():
            _dress(button, name == view, "0")
        _dress(self.open_button, False, "0")
        _dress(self.settings_button, False, "0")


def _button(text: str) -> QPushButton:
    button = QPushButton(text)
    button.setFont(ui_font(12, 500))
    button.setFixedHeight(_HEIGHT)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    # A click leaves the keyboard with the page.
    button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    return button


def _icon_button(icon: str, tip: str) -> QPushButton:
    button = _button("")
    button.setFixedWidth(_ICON_W)
    button.setIcon(design.icon(icon, "#c9cbd0"))
    button.setIconSize(QSize(14, 14))
    button.setToolTip(tip)
    button.setAccessibleName(tip)
    return button


def _dress(button: QPushButton, on: bool, padding: str) -> None:
    button.setStyleSheet(
        f"QPushButton {{ {_ON if on else _OFF} border: none; border-radius: 7px;"
        f" padding: {padding}; }}"
        "QPushButton:hover { background: rgba(255, 255, 255, 0.07); }"
        "QPushButton:focus { border: 1px solid #6f747c; }"
    )
