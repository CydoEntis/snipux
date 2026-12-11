"""One choice of a few, each shown as a small picture."""

from __future__ import annotations

from typing import Callable, Sequence

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QBoxLayout, QLayout, QVBoxLayout, QWidget

from . import palette
from .focus import paint_ring
from .options import ChoiceButton
from .text import description, label

Illustration = Callable[[QPainter, QRectF], None]
_PICTURE_H = 100


class _Picture(QWidget):
    def __init__(self, draw: Illustration):
        super().__init__()
        self._draw = draw
        self.setFixedHeight(_PICTURE_H)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        ground = QPainterPath()
        ground.addRoundedRect(QRectF(self.rect()), 8, 8)
        painter.setClipPath(ground)
        painter.fillPath(ground, QColor(palette.BG_INPUT))
        self._draw(painter, QRectF(self.rect()))
        painter.end()


class _PictureCard(ChoiceButton):
    def __init__(self, value, name: str, note: str, draw: Illustration):
        super().__init__(value, name, note)
        column = QVBoxLayout(self)
        column.setContentsMargins(12, 12, 12, 12)
        column.setSpacing(2)
        column.addWidget(_Picture(draw))
        column.addSpacing(8)
        column.addWidget(label(name))
        column.addWidget(description(note))
        column.addStretch()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(palette.BG_GROUP))
        painter.drawRoundedRect(box, palette.CARD_RADIUS, palette.CARD_RADIUS)
        if self.isChecked():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(palette.accent()), 2))
            painter.drawRoundedRect(
                box.adjusted(1, 1, -1, -1), palette.CARD_RADIUS, palette.CARD_RADIUS
            )
        if self.keyboard_focus:
            paint_ring(painter, box.adjusted(3, 3, -3, -3), 8)
        painter.end()


class PictureCards(QWidget):
    """Radio cards side by side, or one above another where they do not fit.
    `options` are (value, name, description, draw), where `draw(painter, rect)`
    paints the picture: `rect` is the picture's own, 100px tall, already filled
    and clipped."""

    changed = Signal(object)

    def __init__(self, options: Sequence[tuple], value, name: str = ""):
        super().__init__()
        self.setAccessibleName(name)
        row = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        row.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        self.buttons: dict = {}
        for option, text, note, draw in options:
            card = _PictureCard(option, text, note, draw)
            card.clicked.connect(lambda _on=False, chosen=option: self._clicked(chosen))
            self.buttons[option] = card
            row.addWidget(card, 1)
        self._value = value
        self.set_value(value)

    def minimumSizeHint(self) -> QSize:
        """Only as wide as one card: the layout's own answer is all of them
        side by side, which would keep them from ever being stacked."""
        widest = max(card.minimumSizeHint().width() for card in self.buttons.values())
        return QSize(widest, self.layout().minimumSize().height())

    def resizeEvent(self, event) -> None:
        cards = self.buttons.values()
        side_by_side = sum(card.minimumSizeHint().width() for card in cards)
        side_by_side += self.layout().spacing() * (len(cards) - 1)
        direction = (
            QBoxLayout.Direction.LeftToRight
            if event.size().width() >= side_by_side
            else QBoxLayout.Direction.TopToBottom
        )
        if direction != self.layout().direction():
            self.layout().setDirection(direction)
            self.updateGeometry()
        super().resizeEvent(event)

    def value(self):
        return self._value

    def set_value(self, value) -> None:
        self._value = value
        if value in self.buttons:
            self.buttons[value].setChecked(True)

    def _clicked(self, value) -> None:
        if value != self._value:
            self._value = value
            self.changed.emit(value)
