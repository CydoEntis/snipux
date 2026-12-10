"""One choice of a few, side by side."""

from __future__ import annotations

from typing import Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QPushButton, QSizePolicy

from ...winchrome import ui_font
from .focus import KeyboardFocus


class _Segment(KeyboardFocus, QPushButton):
    def __init__(self, value, text: str):
        # "&" would be read as Qt's mnemonic marker.
        super().__init__(text.replace("&", "&&"))
        self.value = value
        self.setProperty("kit", "segment")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFont(ui_font(13, 500))
        self.setFixedHeight(30)
        self.setAccessibleName(text)


class Segmented(QFrame):
    """`options` are (value, text). Arrow keys move between them."""

    changed = Signal(object)

    def __init__(self, options: Sequence[tuple], value, name: str = ""):
        super().__init__()
        self.setProperty("kit", "segmented")
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(name)
        row = QHBoxLayout(self)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(2)
        self._group = QButtonGroup(self)
        self.buttons: dict = {}
        for option, text in options:
            button = _Segment(option, text)
            self.buttons[option] = button
            self._group.addButton(button)
            row.addWidget(button)
        self._group.buttonClicked.connect(self._clicked)
        self._value = value
        self.set_value(value)

    def value(self):
        return self._value

    def set_value(self, value) -> None:
        self._value = value
        if value in self.buttons:
            self.buttons[value].setChecked(True)

    def _clicked(self, button: _Segment) -> None:
        if button.value != self._value:
            self._value = button.value
            self.changed.emit(button.value)
