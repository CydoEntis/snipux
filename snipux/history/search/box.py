"""Where what is looked for is typed."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QPainter
from PySide6.QtWidgets import QLineEdit, QWidget

from ... import design
from ...design import tokens
from ...i18n import tr
from ...winchrome import mono_font, ui_font
from ..metrics import KEY_EDGE, SEARCH_H, SEARCH_W, TEXT, TEXT_MUTED, WELL
from ..paint import ring

_LEAVING_KEYS = (Qt.Key.Key_Down, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Tab)
_ICON = 15
_KEY = 18


class SearchBox(QLineEdit):
    """A magnifier at its left, and at its right the key that gets here."""

    wanted = Signal(str)
    # Done typing: the keyboard is for what was found again.
    left = Signal()

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setPlaceholderText(tr("Search by app or type"))
        self.setAccessibleName(tr("Search recents"))
        self.setFixedHeight(SEARCH_H)
        self.setMaximumWidth(SEARCH_W)
        self.setFont(ui_font(13.0, 400))
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setStyleSheet(
            f"QLineEdit {{ background: {WELL}; color: {TEXT}; border: 1px solid {WELL};"
            f" border-radius: 7px; padding: 0 26px 0 28px; }}"
            f"QLineEdit:focus {{ border-color: {tokens.Color.ACCENT}; }}"
        )
        self.textChanged.connect(self.wanted)

    def begin(self, text: str) -> None:
        """Typed while something else had the keyboard."""
        self.setFocus()
        self.insert(text)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            if not self.text():
                # Nothing to clear: it is the overlay's Escape.
                event.ignore()
                return
            self.clear()
            self.left.emit()
        elif event.key() in _LEAVING_KEYS:
            self.left.emit()
        else:
            super().keyPressEvent(event)
            return
        event.accept()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        at = QRectF(9, (self.height() - _ICON) / 2, _ICON, _ICON)
        design.icon("search", TEXT_MUTED).paint(painter, at.toRect())
        if not self.text():
            self._paint_key(painter)
        painter.end()

    def _paint_key(self, painter: QPainter) -> None:
        key = QRectF(self.width() - _KEY - 8, (self.height() - 16) / 2, _KEY, 16)
        ring(painter, key.adjusted(1, 1, -1, -1), 3, KEY_EDGE)
        painter.setPen(QColor(TEXT_MUTED))
        painter.setFont(mono_font(11.0, 500))
        painter.drawText(key, Qt.AlignmentFlag.AlignCenter, "/")
