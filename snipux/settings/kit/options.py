"""One choice of a few, each with a line saying what it does."""

from __future__ import annotations

from typing import Sequence

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QVBoxLayout

from . import palette
from .card import Card
from .focus import KeyboardFocus, paint_ring
from .text import description, label

_RADIO = 16
_TEXT_LEFT = palette.ROW_PAD_H + _RADIO + 14


class ChoiceButton(KeyboardFocus, QAbstractButton):
    """A checkable button that is as big as the layout inside it."""

    def __init__(self, value, name: str, note: str):
        super().__init__()
        self.value = value
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setAccessibleName(name)
        self.setAccessibleDescription(note)

    def sizeHint(self) -> QSize:
        return self.layout().sizeHint()

    def minimumSizeHint(self) -> QSize:
        return self.layout().minimumSize()


class _Option(ChoiceButton):
    def __init__(self, value, name: str, note: str):
        super().__init__(value, name, note)
        column = QVBoxLayout(self)
        column.setContentsMargins(
            _TEXT_LEFT, palette.ROW_PAD_V, palette.ROW_PAD_H, palette.ROW_PAD_V
        )
        column.setSpacing(2)
        column.addWidget(label(name))
        if note:
            column.addWidget(description(note))
        self.toggled.connect(self._repaint_card)

    def card_fill(self) -> str | None:
        if self.isChecked():
            return palette.BG_GROUP_SELECTED
        return palette.BG_GROUP_HOVER if self.underMouse() and self.isEnabled() else None

    def _repaint_card(self) -> None:
        if self.parentWidget() is not None:
            self.parentWidget().update()

    def enterEvent(self, event) -> None:
        self._repaint_card()

    def leaveEvent(self, event) -> None:
        self._repaint_card()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(palette.DISABLED_OPACITY)
        centre = QPointF(palette.ROW_PAD_H + _RADIO / 2, palette.ROW_PAD_V + _RADIO / 2 + 2)
        ring = palette.accent() if self.isChecked() else palette.TEXT_2
        painter.setPen(QPen(QColor(ring), 1.5))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(centre, _RADIO / 2 - 1, _RADIO / 2 - 1)
        if self.isChecked():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(ring))
            painter.drawEllipse(centre, 4, 4)
        if self.keyboard_focus:
            paint_ring(painter, QRectF(self.rect()).adjusted(3, 3, -3, -3), 7)
        painter.end()


class OptionList(Card):
    """A card of radio rows. `options` are (value, name, description)."""

    changed = Signal(object)

    def __init__(self, options: Sequence[tuple], value, name: str = ""):
        super().__init__()
        self.setAccessibleName(name)
        self.buttons: dict = {}
        for option, text, note in options:
            button = _Option(option, text, note)
            button.clicked.connect(lambda _on=False, chosen=option: self._clicked(chosen))
            self.buttons[option] = button
            self.add(button)
        self._value = value
        self.set_value(value)

    def value(self):
        return self._value

    def set_value(self, value) -> None:
        self._value = value
        if value in self.buttons:
            self.buttons[value].setChecked(True)
        self.update()

    def _clicked(self, value) -> None:
        if value != self._value:
            self._value = value
            self.changed.emit(value)
