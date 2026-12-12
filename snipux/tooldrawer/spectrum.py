"""The colour picker's square of shades and its strip of hues."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

_SQUARE = (216, 120)
_STRIP_H = 12
_KNOB = 14


def _knob(painter: QPainter, centre: QPointF, fill: QColor) -> None:
    painter.setBrush(fill)
    painter.setPen(QPen(QColor(0, 0, 0, 115), 1))
    painter.drawEllipse(centre, _KNOB / 2 + 0.5, _KNOB / 2 + 0.5)
    painter.setPen(QPen(QColor("#ffffff"), 2))
    painter.drawEllipse(centre, _KNOB / 2 - 1, _KNOB / 2 - 1)


class _Draggable(QWidget):
    """Picks where it is pressed and wherever it is dragged to."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.down = False

    def mousePressEvent(self, event) -> None:
        self.down = True
        self._at(event.position(), False)
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self.down:
            self._at(event.position(), False)
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if self.down:
            self.down = False
            self._at(event.position(), True)
        event.accept()

    def _share(self, along: float, length: float) -> float:
        return max(0.0, min(1.0, along / length))


class ShadeSquare(_Draggable):
    """How vivid (across) and how light (up) the hue is. `picked` is
    (saturation, value, done)."""

    picked = Signal(float, float, bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(*_SQUARE)
        self.hue, self.saturation, self.value = 0.0, 1.0, 1.0

    def set_shade(self, hue: float, saturation: float, value: float) -> None:
        self.hue, self.saturation, self.value = hue, saturation, value
        self.update()

    def _at(self, pos: QPointF, done: bool) -> None:
        self.saturation = self._share(pos.x(), self.width())
        self.value = 1.0 - self._share(pos.y(), self.height())
        self.update()
        self.picked.emit(self.saturation, self.value, done)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        shape = QPainterPath()
        shape.addRoundedRect(rect, 8, 8)
        across = QLinearGradient(rect.topLeft(), rect.topRight())
        across.setColorAt(0, QColor("#ffffff"))
        across.setColorAt(1, QColor.fromHsvF(self.hue, 1.0, 1.0))
        painter.fillPath(shape, across)
        down = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        down.setColorAt(0, QColor(0, 0, 0, 0))
        down.setColorAt(1, QColor(0, 0, 0, 255))
        painter.fillPath(shape, down)
        centre = QPointF(self.saturation * rect.width(), (1 - self.value) * rect.height())
        _knob(painter, centre, QColor.fromHsvF(self.hue, self.saturation, self.value))
        painter.end()


class HueStrip(_Draggable):
    """Every hue, left to right. `picked` is (hue, done)."""

    picked = Signal(float, bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(_SQUARE[0], _STRIP_H + 4)
        self.hue = 0.0

    def set_hue(self, hue: float) -> None:
        self.hue = hue
        self.update()

    def _at(self, pos: QPointF, done: bool) -> None:
        self.hue = min(self._share(pos.x(), self.width()), 0.999)
        self.update()
        self.picked.emit(self.hue, done)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        strip = QRectF(0, 2, self.width(), _STRIP_H)
        hues = QLinearGradient(strip.topLeft(), strip.topRight())
        for step in range(7):
            hues.setColorAt(step / 6, QColor.fromHsvF(min(step / 6, 0.999), 1.0, 1.0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(hues)
        painter.drawRoundedRect(strip, _STRIP_H / 2, _STRIP_H / 2)
        centre = QPointF(self.hue * strip.width(), strip.center().y())
        _knob(painter, centre, QColor.fromHsvF(self.hue, 1.0, 1.0))
        painter.end()
