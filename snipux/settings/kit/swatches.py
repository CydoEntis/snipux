"""A row of colours to pick one of."""

from __future__ import annotations

from typing import Sequence

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QWidget

from . import palette
from .focus import paint_ring
from .options import ChoiceButton

# For a swatch that is no one colour, such as "match my desktop".
_MANY = ("#ef4444", "#facc15", "#a8e05f", "#38bdf8", "#b794ff")
# Room round the circle for the selected ring and the focus ring.
_AROUND = 12


class _Swatch(ChoiceButton):
    def __init__(self, value, name: str, colour, diameter: int):
        super().__init__(value, name, "")
        self._colours = (colour,) if isinstance(colour, str) else tuple(colour or _MANY)
        self._diameter = diameter
        self.setToolTip(name)
        self.setFixedSize(diameter + _AROUND, diameter + _AROUND)

    def sizeHint(self) -> QSize:
        return self.size()

    def minimumSizeHint(self) -> QSize:
        return self.size()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(palette.DISABLED_OPACITY)
        inset = _AROUND / 2
        circle = QRectF(inset, inset, self._diameter, self._diameter)
        painter.setPen(Qt.PenStyle.NoPen)
        sweep = 360 * 16 // len(self._colours)
        for index, colour in enumerate(self._colours):
            painter.setBrush(QColor(colour))
            if len(self._colours) == 1:
                painter.drawEllipse(circle)
            else:
                painter.drawPie(circle, index * sweep, sweep)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(255, 255, 255, 31), 1))
        painter.drawEllipse(circle.adjusted(0.5, 0.5, -0.5, -0.5))
        if self.isChecked():
            painter.setPen(QPen(QColor(self._colours[0]), 2))
            painter.drawEllipse(circle.adjusted(-3, -3, 3, 3))
        if self.keyboard_focus:
            paint_ring(painter, QRectF(self.rect()), 8)
        painter.end()


class Swatches(QWidget):
    """`options` are (value, name, colour): `colour` is `#rrggbb`, a
    sequence of them for a pie, or None for a many-coloured one. `small` is
    24px rather than 28px."""

    changed = Signal(object)

    def __init__(
        self, options: Sequence[tuple], value, name: str = "", *, small: bool = False
    ):
        super().__init__()
        self.setAccessibleName(name)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._diameter = 24 if small else 28
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.setSpacing(0)
        self.buttons: dict = {}
        self._value = value
        self.set_options(options)

    def set_options(self, options: Sequence[tuple]) -> None:
        """Replace the swatches, keeping the value."""
        for button in self.buttons.values():
            self._row.removeWidget(button)
            button.hide()
            button.setParent(None)
            button.deleteLater()
        self.buttons = {}
        for option, text, colour in options:
            swatch = _Swatch(option, text, colour, self._diameter)
            swatch.clicked.connect(lambda _on=False, chosen=option: self._clicked(chosen))
            self.buttons[option] = swatch
            self._row.addWidget(swatch)
        self.set_value(self._value)

    def value(self):
        return self._value

    def set_value(self, value) -> None:
        """A value with no swatch of its own leaves none selected."""
        self._value = value
        for option, button in self.buttons.items():
            button.setAutoExclusive(False)
            button.setChecked(option == value)
            button.setAutoExclusive(True)

    def _clicked(self, value) -> None:
        if value != self._value:
            self._value = value
            self.changed.emit(value)
