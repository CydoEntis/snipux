"""A segmented control: Hide's three ways, or a label with or without a box."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QWidget

from ...i18n import tr
from . import panel

CHOICES = {
    "hide": (("blur", tr("Blur")), ("pixelate", tr("Pixelate")), ("blackout", tr("Redact"))),
    "text": (("plain", tr("Plain")), ("label", tr("Label"))),
}


class ModeRow(QWidget):
    modePicked = Signal(str)

    def __init__(self):
        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setObjectName("segments")
        self.setStyleSheet(
            "#segments { background: rgba(255, 255, 255, 0.05); border-radius: 8px; }"
        )
        row = QHBoxLayout(self)
        row.setContentsMargins(2, 2, 2, 2)
        row.setSpacing(2)
        self.buttons = {}
        for choices in CHOICES.values():
            for value, label in choices:
                button = panel.button(label)
                button.setText(label)
                button.setFixedHeight(28)
                button.clicked.connect(lambda _=False, v=value: self.modePicked.emit(v))
                self.buttons[value] = button
                row.addWidget(button, 1)

    def show_choices(self, mode: str, current: str) -> None:
        shown = {value for value, _label in CHOICES[mode]}
        for value, button in self.buttons.items():
            button.setVisible(value in shown)
            on = value == current
            panel.style_button(
                button,
                panel.PRESSED_CSS if on else "transparent",
                panel.TEXT if on else panel.MUTED,
                radius=6,
            )
