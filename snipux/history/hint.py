"""The one line at the bottom that says which keys do what."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFontMetrics, QPainter
from PySide6.QtWidgets import QWidget

from ..i18n import tr
from ..winchrome import mono_font, ui_font
from .metrics import HINT_BOTTOM, TEXT_MUTED, TEXT_SOFT, WELL
from .paint import faded, panel

_PAD, _BETWEEN, _AFTER_KEY, _H = 14, 16, 5, 30


class Hint(QWidget):
    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.parts: list[tuple[str, str]] = []
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def show_view(self, view: str) -> None:
        grid = view == "grid"
        self.parts = [
            ("← → ↑ ↓" if grid else "← →", tr("browse")),
            ("Enter", tr("copy")),
            ("Space", tr("preview")),
            ("G", tr("clothesline") if grid else tr("grid")),
        ]
        self.place()
        self.update()

    def place(self) -> None:
        keys, words = QFontMetrics(mono_font(11.0, 500)), QFontMetrics(ui_font(12.0, 400))
        wide = sum(
            keys.horizontalAdvance(key) + _AFTER_KEY + words.horizontalAdvance(said)
            for key, said in self.parts
        )
        self.resize(wide + 2 * _PAD + _BETWEEN * (len(self.parts) - 1), _H)
        room = self.parentWidget().contentsRect()
        self.move(
            room.x() + (room.width() - self.width()) // 2,
            room.y() + room.height() - HINT_BOTTOM - _H,
        )

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        panel(painter, QRectF(self.rect()), 10, faded(WELL, 0.92))
        x = _PAD
        for key, said in self.parts:
            x = self._draw(painter, x, key, mono_font(11.0, 500), TEXT_SOFT) + _AFTER_KEY
            x = self._draw(painter, x, said, ui_font(12.0, 400), TEXT_MUTED) + _BETWEEN
        painter.end()

    def _draw(self, painter: QPainter, x: int, text: str, font, colour: str) -> int:
        painter.setFont(font)
        painter.setPen(QColor(colour))
        wide = painter.fontMetrics().horizontalAdvance(text)
        painter.drawText(x, 0, wide + 1, _H, Qt.AlignmentFlag.AlignVCenter, text)
        return x + wide
