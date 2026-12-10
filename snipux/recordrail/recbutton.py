"""The red Record button: a white dot and a word."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QPainter

from snipux.rail import RailButton, style

_DOT, _GAP, _PAD = 9, 7, 12


class RecButton(RailButton):
    def __init__(self, tip: str, key: str, **kwargs):
        super().__init__(tip=tip, key=key, tone="stop", **kwargs)

    def stand_alone(self) -> None:
        """Round on both sides, with no arrow beside it."""
        self._corners = "all"
        self.update()

    def sizeHint(self) -> QSize:
        words = QFontMetricsF(style.font(13, 600)).horizontalAdvance(self.label)
        return QSize(round(words) + _DOT + _GAP + 2 * _PAD, style.Metric.BUTTON)

    def paint_content(self, painter: QPainter, rect: QRectF, colour: QColor) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colour)
        painter.drawEllipse(QRectF(rect.left() + _PAD, rect.center().y() - _DOT / 2, _DOT, _DOT))
        painter.setPen(colour)
        painter.setFont(style.font(13, 600))
        painter.drawText(
            rect.adjusted(_PAD + _DOT + _GAP, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, self.label
        )
