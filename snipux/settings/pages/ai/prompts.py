"""Things to ask an AI app once Snipux is in it, each a chip that copies
itself."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QVBoxLayout, QWidget

from ....i18n import tr
from ....winchrome import ui_font
from ... import kit

_SAID_MS = 2200


def _prompts() -> list[str]:
    return [
        tr("Take a screenshot and tell me what's wrong"),
        tr("Let me snip the error, then help me fix it"),
        tr("Record my screen for 10 seconds"),
        tr("Read the text on my screen"),
        tr("Put my last screenshot on a nice background"),
    ]


class Prompts(QWidget):
    def __init__(self):
        super().__init__()
        self.chips = [self._chip(prompt) for prompt in _prompts()]
        self.note = kit.description(tr("Click one to copy it, then paste it into your AI app."))
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(10)
        column.addWidget(kit.Flow(*self.chips, spacing=8))
        column.addWidget(self.note)

    def _chip(self, prompt: str) -> kit.Button:
        chip = kit.Button(prompt, small=True)
        chip.setProperty("kit", "chip")
        chip.setFont(ui_font(13, 400))
        chip.setCursor(Qt.CursorShape.PointingHandCursor)
        chip.clicked.connect(lambda _on=False, said=prompt: self.copy(said))
        return chip

    def copy(self, prompt: str) -> None:
        QGuiApplication.clipboard().setText(prompt)
        self.note.setText(tr("Copied. Paste it into your AI app."))
        QTimer.singleShot(_SAID_MS, lambda: self.note.setText(
            tr("Click one to copy it, then paste it into your AI app.")
        ))
