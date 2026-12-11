"""One thing pegged to the line."""

from __future__ import annotations

from PySide6.QtCore import QMargins, QPointF, QRectF
from PySide6.QtGui import QColor, QPainter, QTransform
from PySide6.QtWidgets import QWidget

from .card import Card, Context
from .entries import Entry
from .metrics import PEG, PEG_ABOVE, PEG_H, PEG_SHADE, PEG_W, SWING_ROOM, TILTS
from .paint import faded, rounded

_MARGINS = QMargins(SWING_ROOM, PEG_ABOVE, SWING_ROOM, SWING_ROOM)


class HungCard(Card):
    """A card hanging by its peg, a little off straight. How depends only on
    where it is on the line, so it does not jump when the line is rebuilt."""

    def __init__(self, entry: Entry, context: Context, place: int, width: int, parent: QWidget):
        self._angle = TILTS[place % len(TILTS)]
        self._swing = 0.0
        super().__init__(entry, context, width, _MARGINS, parent)

    @property
    def pegged_at(self) -> int:
        """Where the rope goes behind it, along its own width."""
        return self.width() // 2

    def set_swing(self, degrees: float) -> None:
        self._swing = degrees
        self.update()

    def _tilt(self) -> QTransform:
        peg = QPointF(self.pegged_at, self.margins.top())
        turned = QTransform()
        turned.translate(peg.x(), peg.y())
        turned.rotate(self._angle + self._swing)
        turned.translate(-peg.x(), -peg.y())
        return turned

    def _paint(self, painter: QPainter) -> None:
        super()._paint(painter)
        self._paint_peg(painter)

    def _paint_peg(self, painter: QPainter) -> None:
        peg = QRectF(self.pegged_at - PEG_W / 2, 0, PEG_W, PEG_H)
        rounded(painter, peg.translated(0, 2), 3, faded("#000000", 0.35))
        rounded(painter, peg, 3, QColor(PEG))
        painter.fillRect(peg.adjusted(PEG_W - 3, 1, -1, -1), faded(PEG_SHADE, 0.6))
