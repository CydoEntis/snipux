"""An entry in a list, as a pill that may be removed."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy

from ...i18n import tr
from ...winchrome import mono_font, ui_font
from .buttons import IconButton


class Tag(QFrame):
    removed = Signal(str)

    def __init__(self, text: str, *, removable: bool = False, mono: bool = False):
        super().__init__()
        self.text = text
        self.setProperty("kit", "tag")
        self.setFixedHeight(30)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 0, 3 if removable else 10, 0)
        row.setSpacing(6)
        words = QLabel(text)
        words.setTextFormat(Qt.TextFormat.PlainText)
        words.setFont(mono_font(12) if mono else ui_font(13, 400))
        row.addWidget(words)
        self.remove_button: IconButton | None = None
        if removable:
            self.remove_button = IconButton("close", tr("Remove {name}", name=text), size=24)
            self.remove_button.clicked.connect(lambda: self.removed.emit(self.text))
            row.addWidget(self.remove_button)
