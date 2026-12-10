"""The text bar's buttons that draw something other than an icon."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from snipux.rail import RailButton, style

_SIDE = style.Metric.BUTTON_SMALL
_DOT_W, _DOT_D = 22, 18


class BoldButton(RailButton):
    def __init__(self, tip: str, key: str):
        super().__init__(tip=tip, key=key, size=_SIDE)

    def paint_content(self, painter: QPainter, rect: QRectF, colour: QColor) -> None:
        painter.setFont(style.font(15, 800))
        painter.setPen(colour)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "B")


class BoxButton(RailButton):
    """An "A" on a tinted rounded box."""

    def __init__(self, tip: str):
        super().__init__(tip=tip, size=_SIDE)

    def paint_content(self, painter: QPainter, rect: QRectF, colour: QColor) -> None:
        box = QRectF(0, 0, 18, 14)
        box.moveCenter(rect.center())
        tint = QColor(colour)
        tint.setAlphaF(0.25)
        painter.setBrush(tint)
        painter.setPen(QPen(colour, 1.4))
        painter.drawRoundedRect(box, 3, 3)
        painter.setFont(style.font(11, 700))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, "A")


class ColourDot(RailButton):
    def __init__(self, colour: str, name: str):
        super().__init__(tip=name, size=_SIDE, width=_DOT_W)
        self.colour = colour

    def paint_content(self, painter: QPainter, rect: QRectF, colour: QColor) -> None:
        centre = rect.center()
        radius = _DOT_D / 2
        painter.setPen(Qt.PenStyle.NoPen)
        if self.is_on:
            radius -= 2
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(self.colour), 1.5))
            painter.drawEllipse(centre, radius + 3, radius + 3)
            painter.setPen(Qt.PenStyle.NoPen)
        else:
            # So the black one shows on the dark bar.
            edge = QColor("#ffffff")
            edge.setAlphaF(0.22)
            painter.setPen(QPen(edge, 1))
        painter.setBrush(QColor(self.colour))
        painter.drawEllipse(QPointF(centre), radius, radius)

    def _paint_ground(self, painter: QPainter) -> None:
        """None: the ring is what says which is picked."""


class SizeValue(QWidget):
    """The label's size, between the two steppers."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.value = 0
        self.setFixedSize(_SIDE, _SIDE)

    def set_value(self, value: int) -> None:
        self.value = value
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        font: QFont = style.font(12, mono=True)
        painter.setFont(font)
        painter.setPen(style.colour("text"))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, str(self.value))
        painter.end()
