"""The mark that says which part of a recording to look closer at."""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QPainter, QPainterPath

from .base import Shape, rect_from_corners


@dataclass
class CloseUp(Shape):
    """For its `span`, the part of the picture that fills it. Nothing is
    painted in any export, or over the picture but by the window it is
    edited in."""

    start: QPointF = field(default_factory=QPointF)
    end: QPointF = field(default_factory=QPointF)

    @property
    def rect(self) -> QRectF:
        return rect_from_corners(self.start, self.end)

    def draw(self, painter: QPainter) -> None:
        pass

    def hit_test(self, point: QPointF) -> bool:
        # Its edge: what is inside it is the recording, to draw on and to
        # click to play.
        path = QPainterPath()
        path.addRect(self.rect)
        return self._stroke_hit_test(path, point)
