"""The rope: where it hangs, and drawing it."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen

from .metrics import ROPE, ROPE_SAG, ROPE_SHADE, ROPE_TOP, ROPE_W


class Rope:
    """Across the whole of `size`, tied past both edges of it."""

    def __init__(self, size: QSize):
        self._width = max(1, size.width())
        self._top = size.height() * ROPE_TOP
        self._sag = size.height() * ROPE_SAG

    @property
    def lowest(self) -> float:
        return self._top + self._sag

    def y_at(self, x: float) -> float:
        across = 2 * x / self._width - 1
        return self._top + self._sag * (1 - across * across)

    def paint(self, painter: QPainter) -> None:
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.translate(0, 1.5)
        painter.strokePath(self._path(), QPen(QColor(ROPE_SHADE), ROPE_W))
        painter.translate(0, -1.5)
        painter.strokePath(self._path(), QPen(QColor(ROPE), ROPE_W))

    def _path(self) -> QPainterPath:
        # A quadratic curve with its control point twice as deep as it hangs
        # is exactly the parabola `y_at` answers.
        path = QPainterPath(QPointF(0, self._top))
        path.quadTo(
            QPointF(self._width / 2, self._top + 2 * self._sag),
            QPointF(self._width, self._top),
        )
        return path
