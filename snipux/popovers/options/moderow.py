"""A segmented control: one of a few ways to do the same thing -- Hide's
ways, a label with or without a box, a highlighter's snap, a label's face."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QWidget

from ...design import tokens
from ...i18n import tr
from ...shapes.fonts import text_font
from . import panel

CHOICES = {
    "hide": (("blur", tr("Blur")), ("pixelate", tr("Pixelate")), ("blackout", tr("Redact"))),
    "obscure": (("blur", tr("Blur")), ("pixelate", tr("Pixelate"))),
    "text": (("plain", tr("Plain")), ("label", tr("Label"))),
    "snap": tuple(tokens.SNAP_CYCLE),
    "font": (
        ("sans", tr("Sans")), ("serif", tr("Serif")),
        ("mono", tr("Mono")), ("hand", tr("Handwritten")),
    ),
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
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(2, 2, 2, 2)
        self._row.setSpacing(2)
        self.buttons = {}
        self._mode: str | None = None
        self.current: str | None = None

    def show_choices(self, mode: str, current: str) -> None:
        if mode != self._mode:
            self._build(mode)
        self.current = current
        for value, button in self.buttons.items():
            on = value == current
            panel.style_button(
                button,
                panel.PRESSED_CSS if on else "transparent",
                panel.TEXT if on else panel.MUTED,
                radius=6,
            )

    def _build(self, mode: str) -> None:
        """Its buttons for `mode`. Two modes can share a value -- blur is one
        of Hide's ways and one of obscure's -- so each mode has its own."""
        self._mode = mode
        for button in self.buttons.values():
            self._row.removeWidget(button)
            button.hide()
            button.deleteLater()
        self.buttons = {}
        for value, label in CHOICES[mode]:
            button = panel.button(label)
            button.setText(label)
            button.setFixedHeight(28)
            if mode == "font":
                # Its name would not fit four abreast: each face shows itself.
                button.setText("Aa")
                button.setFont(text_font(value, 15 if value == "hand" else 13, bold=True))
            button.clicked.connect(lambda _=False, v=value: self.modePicked.emit(v))
            self.buttons[value] = button
            self._row.addWidget(button, 1)
            # Added to a row that may be showing already, which does not
            # show it for them.
            button.show()
