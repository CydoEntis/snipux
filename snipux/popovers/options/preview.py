"""What the next mark will look like, beside the slider."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from ...winchrome import ui_font
from . import panel


class Preview(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(40, 22)
        self._kind, self._value, self._colour = "stroke", 4, panel.TEXT

    def show_size(self, kind: str, value: float, colour: str | None) -> None:
        self._kind, self._value, self._colour = kind, value, colour or panel.ICON
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        {
            "stroke": self._squiggle, "highlight": self._squiggle, "step": self._step,
            "text": self._words, "strength": self._blurred, "dim": self._dimmed,
        }[self._kind](painter)
        painter.end()

    def _squiggle(self, painter: QPainter) -> None:
        path = QPainterPath(QPointF(3, 15))
        path.cubicTo(9, 3, 15, 21, 21, 11)
        path.cubicTo(27, 1, 32, 3, 37, 9)
        wide = self._kind == "highlight"
        colour = QColor(self._colour)
        if wide:
            colour.setAlphaF(0.5)
        width = min(self._value * 0.45, 14) if wide else min(self._value, 14)
        cap = Qt.PenCapStyle.FlatCap if wide else Qt.PenCapStyle.RoundCap
        painter.setPen(QPen(colour, max(1.0, width), Qt.PenStyle.SolidLine, cap))
        painter.drawPath(path)

    def _step(self, painter: QPainter) -> None:
        diameter = max(10.0, min(self._value * 0.55, 22.0))
        dot = QRectF(20 - diameter / 2, 11 - diameter / 2, diameter, diameter)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(self._colour))
        painter.drawEllipse(dot)
        painter.setPen(QColor("#12160a"))
        painter.setFont(ui_font(max(7.0, diameter * 0.6), 700))
        painter.drawText(dot, Qt.AlignmentFlag.AlignCenter, "1")

    def _words(self, painter: QPainter) -> None:
        painter.setPen(QColor(self._colour))
        painter.setFont(ui_font(max(9.0, min(self._value * 0.7, 19.0)), 700))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Aa")

    def _blurred(self, painter: QPainter) -> None:
        painter.setFont(ui_font(14, 700))
        faint = QColor(panel.ICON)
        faint.setAlpha(55)
        painter.setPen(faint)
        reach = min(self._value / 8, 3.0)
        for across in (-reach, 0.0, reach):
            for down in (-reach / 2, reach / 2):
                painter.drawText(
                    QRectF(self.rect()).translated(across, down),
                    Qt.AlignmentFlag.AlignCenter, "Aa",
                )

    def _dimmed(self, painter: QPainter) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 90))
        painter.drawRoundedRect(QRectF(self.rect()), 4, 4)
        painter.setBrush(QColor(0, 0, 0, round(self._value * 2.55)))
        painter.drawRoundedRect(QRectF(self.rect()), 4, 4)
        painter.setPen(QPen(QColor(panel.ICON), 1.5))
        painter.setBrush(QColor(255, 255, 255, 90))
        painter.drawRoundedRect(QRectF(9, 4, 22, 14), 3, 3)
