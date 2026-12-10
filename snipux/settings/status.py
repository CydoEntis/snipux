"""The tick at the foot of the sidebar that shows a change was saved."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from .. import design
from ..i18n import tr
from ..winchrome import ui_font
from .kit import palette

_SAVED_MS = 1400
_ICON = 15
# What the sidebar leaves the words. A wrapped label in a column is given one
# line's height unless told how many it needs.
_TEXT_W = palette.SIDEBAR_W - 2 * 20 - _ICON - 8


class SaveStatus(QWidget):
    """Nothing, a tick for a moment after a write, or why one failed -- which
    stays until a write succeeds."""

    def __init__(self):
        super().__init__()
        self._icon = QLabel()
        self._icon.setFixedSize(_ICON, _ICON)
        self.text = QLabel()
        self.text.setFont(ui_font(13, 400))
        self.text.setWordWrap(True)
        row = QHBoxLayout(self)
        row.setContentsMargins(6, 0, 6, 0)
        row.setSpacing(8)
        row.addWidget(self._icon, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(self.text, 1)
        self._back = QTimer(self)
        self._back.setSingleShot(True)
        self._back.setInterval(_SAVED_MS)
        self._back.timeout.connect(self.show_idle)
        self.show_idle()

    def show_idle(self) -> None:
        self.text.clear()
        self.setAccessibleName("")
        self.hide()

    def show_saved(self) -> None:
        self._say("", palette.accent(), "check")
        self.setAccessibleName(tr("Saved"))
        self._back.start()

    def show_failed(self, message: str) -> None:
        self._back.stop()
        self._say(message, palette.WARN, "close")

    def _say(self, text: str, colour: str, icon: str) -> None:
        self.state_colour = colour
        self.text.setText(text)
        self.text.setStyleSheet(f"color: {colour};")
        self.text.setMinimumHeight(self.text.heightForWidth(_TEXT_W) if text else 0)
        self._icon.setPixmap(design.icon(icon, colour).pixmap(_ICON, _ICON))
        self.setAccessibleName(text)
        self.show()
