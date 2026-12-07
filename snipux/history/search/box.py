"""Where what is looked for is typed."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QLineEdit, QWidget

from ...design import tokens
from ...i18n import tr
from ...winchrome import ui_font
from ..metrics import SEARCH_H

_LEAVING_KEYS = (Qt.Key.Key_Down, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Tab)


class SearchBox(QLineEdit):
    wanted = Signal(str)
    # Done typing: the keyboard is for what was found again.
    left = Signal()

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setPlaceholderText(tr("Search"))
        self.setAccessibleName(tr("Search recents"))
        self.setFixedHeight(SEARCH_H)
        self.setFont(ui_font(13.0, 400))
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setClearButtonEnabled(True)
        win = tokens.Win
        self.setStyleSheet(
            f"QLineEdit {{ background: {win.CONTROL_BG}; color: {win.TEXT_PRIMARY};"
            f" border: 1px solid {win.CONTROL_BORDER_HOVER};"
            f" border-radius: {SEARCH_H // 2}px; padding: 0 12px; }}"
            f"QLineEdit:focus {{ border-color: {tokens.Color.ACCENT}; }}"
        )
        self.textChanged.connect(self.wanted)

    def begin(self, text: str) -> None:
        """Typed while something else had the keyboard."""
        self.setFocus()
        self.insert(text)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape and self.text():
            self.clear()
            self.left.emit()
        elif event.key() in _LEAVING_KEYS:
            self.left.emit()
        else:
            super().keyPressEvent(event)
            return
        event.accept()
