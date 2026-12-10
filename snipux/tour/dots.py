"""A dot for each page of the tour, the one being read drawn long in the accent."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from snipux.design import tokens
from snipux.i18n import tr

_DOT = 7
_CURRENT_W = 20
_GAP = 7


class PageDots(QWidget):
    def __init__(self, count: int, parent: QWidget | None = None):
        super().__init__(parent)
        self.count = count
        self.current = 0
        self.setFixedSize(self.sizeHint())

    def sizeHint(self) -> QSize:
        return QSize(_CURRENT_W + (self.count - 1) * (_DOT + _GAP), _DOT)

    def show_page(self, index: int) -> None:
        self.current = index
        self.setAccessibleName(tr("Page {page} of {pages}", page=index + 1, pages=self.count))
        self.update()

    def dot_rects(self) -> list[QRectF]:
        """Left to right, in this widget's logical pixels."""
        rects, left = [], 0.0
        for index in range(self.count):
            width = _CURRENT_W if index == self.current else _DOT
            rects.append(QRectF(left, 0, width, _DOT))
            left += width + _GAP
        return rects

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        for index, dot in enumerate(self.dot_rects()):
            current = index == self.current
            colour = QColor(tokens.Color.ACCENT if current else tokens.Win.TOGGLE_OFF)
            painter.setBrush(colour)
            painter.drawRoundedRect(dot, _DOT / 2, _DOT / 2)
        painter.end()
