"""One of six places on a screen, picked on a small drawing of it."""

from __future__ import annotations

from typing import Sequence

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QButtonGroup, QWidget

from . import palette
from .focus import KeyboardFocus, paint_ring

_WIDTH, _HEIGHT = 136, 84
_MARGIN = 6
_SPOT_W, _SPOT_H = 32, 22
_MARK_W, _MARK_H = 26, 12


class _Spot(KeyboardFocus, QAbstractButton):
    """A little card where the real one would go."""

    def __init__(self, value: str, name: str, parent: QWidget):
        super().__init__(parent)
        self.value = value
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setFixedSize(_SPOT_W, _SPOT_H)
        self.setAccessibleName(name)
        self.setToolTip(name)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        mark = QRectF(
            (self.width() - _MARK_W) / 2, (self.height() - _MARK_H) / 2, _MARK_W, _MARK_H
        )
        if self.isChecked():
            fill = QColor(palette.accent())
        else:
            fill = QColor(palette.TEXT_2)
            fill.setAlphaF(0.7 if self.underMouse() else 0.3)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(mark, 3, 3)
        if self.keyboard_focus:
            paint_ring(painter, QRectF(self.rect()).adjusted(1, 1, -1, -1), 5)
        painter.end()


class CornerPicker(QWidget):
    """`options` are (value, name), a value being "top" or "bottom", then
    "_left", "_centre" or "_right"."""

    changed = Signal(object)

    def __init__(self, options: Sequence[tuple], value, name: str = ""):
        super().__init__()
        self.setAccessibleName(name)
        self.setFixedSize(_WIDTH, _HEIGHT)
        self._group = QButtonGroup(self)
        self.buttons: dict = {}
        for option, text in options:
            spot = _Spot(option, text, self)
            spot.move(*_position(option))
            self.buttons[option] = spot
            self._group.addButton(spot)
        self._group.buttonClicked.connect(self._clicked)
        self._value = value
        self.set_value(value)

    def value(self):
        return self._value

    def set_value(self, value) -> None:
        self._value = value
        if value in self.buttons:
            self.buttons[value].setChecked(True)

    def _clicked(self, spot: _Spot) -> None:
        if spot.value != self._value:
            self._value = spot.value
            self.changed.emit(spot.value)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        edge = QColor(palette.TEXT_2)
        edge.setAlphaF(0.35)
        painter.setPen(QPen(edge, 1))
        painter.setBrush(QColor(palette.BG_INPUT))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
        painter.end()


def _position(value: str) -> tuple[int, int]:
    """The top left of a spot in the drawing."""
    down, across = value.split("_")
    x = {"left": _MARGIN, "centre": (_WIDTH - _SPOT_W) // 2,
         "right": _WIDTH - _SPOT_W - _MARGIN}[across]
    y = _MARGIN if down == "top" else _HEIGHT - _SPOT_H - _MARGIN
    return x, y
