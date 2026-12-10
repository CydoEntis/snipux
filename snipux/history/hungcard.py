"""One thing pegged to the line."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSizeF
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from .card import Card
from .entries import Entry
from .metrics import PEG, PEG_H, PEG_OVERLAP, PEG_SHADE, PEG_W, PICTURE_MAX_RATIO, SWING_ROOM

# Degrees. How a card hangs depends only on where it is on the line, so it
# does not jump when the line is rebuilt.
_TILTS = (-1.3, 0.9, -0.6, 1.4, -1.0, 0.7)


class HungCard(Card):
    """A card that hangs at an angle until it is pointed at."""

    def __init__(self, entry: Entry, place: int, picture_h: int, parent: QWidget):
        super().__init__(entry, QSizeF(picture_h * PICTURE_MAX_RATIO, picture_h), parent)
        self._tilt = _TILTS[place % len(_TILTS)]
        self._swing = 0.0
        card = self._card_size()
        self.resize(
            card.width() + 2 * SWING_ROOM,
            card.height() + PEG_H - PEG_OVERLAP + SWING_ROOM,
        )
        self._add_buttons()

    def _card_rect(self) -> QRectF:
        size = self._card_size()
        return QRectF(SWING_ROOM, PEG_H - PEG_OVERLAP, size.width(), size.height())

    @property
    def pegged_at(self) -> int:
        """Where the rope goes behind it, along its own width."""
        return self.width() // 2

    def set_swing(self, degrees: float) -> None:
        self._swing = degrees
        self.update()

    def _paint(self, painter: QPainter) -> None:
        if not self._is_held():
            peg = QPointF(self.pegged_at, 0)
            painter.translate(peg)
            painter.rotate(self._tilt + self._swing)
            painter.translate(-peg)
        super()._paint(painter)
        self._paint_peg(painter)

    def _paint_peg(self, painter: QPainter) -> None:
        peg = QRectF(self.pegged_at - PEG_W / 2, 0.5, PEG_W, PEG_H)
        painter.setPen(QPen(QColor(PEG_SHADE), 1))
        painter.setBrush(QColor(PEG))
        painter.drawRoundedRect(peg, 3, 3)
        spring = peg.top() + PEG_H * 0.4
        painter.setPen(QPen(QColor(PEG_SHADE), 2))
        painter.drawLine(QPointF(peg.left(), spring), QPointF(peg.right(), spring))
