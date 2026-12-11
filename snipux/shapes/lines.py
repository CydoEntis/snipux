"""The straight marks: line and arrow."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from PySide6.QtCore import QPointF
from PySide6.QtGui import QPainter, QPainterPath

from .base import Shape
from .style import check_style, line_pen


@dataclass
class Line(Shape):
    """A straight stroke between two image-pixel points, in any
    `DASH_CYCLE` line style (`dash`; see `line_pen`)."""

    start: QPointF = field(default_factory=QPointF)
    end: QPointF = field(default_factory=QPointF)
    dash: str = "solid"

    def __post_init__(self) -> None:
        check_style(self)

    def draw(self, painter: QPainter) -> None:
        painter.setPen(line_pen(self))
        painter.drawLine(self.start, self.end)

    def hit_test(self, point: QPointF) -> bool:
        path = QPainterPath()
        path.moveTo(self.start)
        path.lineTo(self.end)
        return self._stroke_hit_test(path, point)


@dataclass
class Arrow(Shape):
    """A straight shaft plus a filled arrowhead at `end`.

    Geometry per docs/design/overlay-redesign.md's "Drawing": the head is a
    filled isosceles triangle sized from the stroke width (floored so it
    stays visible at any width but never dwarfs a thin stroke), and the
    shaft stops short of the tip by a fraction of the head's own length so
    a thick shaft's round cap never shows through the filled head.

    `dash` styles the shaft alone. The head is a fill rather than a stroke,
    so it stays solid whatever the shaft is -- as in the handoff, which
    draws it as a polygon beside the dashed line. `both` puts a head on
    `start` too.
    """

    HEAD_LENGTH_MIN = 10.0
    HEAD_LENGTH_FACTOR = 3.4
    HEAD_HALF_WIDTH_MIN = 7.0
    HEAD_HALF_WIDTH_FACTOR = 2.2
    SHAFT_STOP_FRACTION = 0.55

    start: QPointF = field(default_factory=QPointF)
    end: QPointF = field(default_factory=QPointF)
    dash: str = "solid"
    both: bool = False

    def __post_init__(self) -> None:
        check_style(self)

    def draw(self, painter: QPainter) -> None:
        dx = self.end.x() - self.start.x()
        dy = self.end.y() - self.start.y()
        shaft_length = math.hypot(dx, dy)

        if shaft_length == 0:
            # Solid whatever `dash` says: a pattern laid along no length at
            # all draws nothing.
            painter.setPen(self._pen())
            painter.drawLine(self.start, self.end)  # degenerate arrow: a dot
            return

        # Unit vector along the shaft, tip-ward: what shortens the shaft and,
        # with its perpendicular, builds the head's base corners, without
        # resorting to trig.
        ux, uy = dx / shaft_length, dy / shaft_length
        head_length, head_half_width = self._head_size()

        # Stops short of `end` by SHAFT_STOP_FRACTION of the head's own
        # length -- the design doc's "so it does not poke through the tip".
        shaft_stop = head_length * self.SHAFT_STOP_FRACTION
        shaft_end = QPointF(self.end.x() - ux * shaft_stop, self.end.y() - uy * shaft_stop)
        shaft_start = self.start
        if self.both:
            shaft_start = QPointF(
                self.start.x() + ux * shaft_stop, self.start.y() + uy * shaft_stop
            )
        painter.setPen(line_pen(self))
        painter.drawLine(shaft_start, shaft_end)
        head = (head_length, head_half_width)
        painter.fillPath(self._head_path(self.end, ux, uy, *head), self.colour)
        if self.both:
            painter.fillPath(self._head_path(self.start, -ux, -uy, *head), self.colour)

    def _head_size(self) -> tuple[float, float]:
        """The head's length and half its width.

        Sized in logical pixels, floors included, and only then scaled: a
        floor is a length too, and scaling the stroke but not the floor would
        export a thin arrow with a smaller head than the screen drew.
        """
        return (
            self._scaled(max(self.HEAD_LENGTH_MIN, self.stroke_width * self.HEAD_LENGTH_FACTOR)),
            self._scaled(
                max(self.HEAD_HALF_WIDTH_MIN, self.stroke_width * self.HEAD_HALF_WIDTH_FACTOR)
            ),
        )

    def _head_path(
        self, tip: QPointF, ux: float, uy: float, length: float, half_width: float
    ) -> QPainterPath:
        """A head's triangle, its tip at `tip`, along the unit vector `(ux, uy)`."""
        px, py = -uy, ux
        base_x = tip.x() - ux * length
        base_y = tip.y() - uy * length
        head = QPainterPath()
        head.moveTo(tip)
        head.lineTo(QPointF(base_x + px * half_width, base_y + py * half_width))
        head.lineTo(QPointF(base_x - px * half_width, base_y - py * half_width))
        head.closeSubpath()
        return head

    def hit_test(self, point: QPointF) -> bool:
        # Hit-tests the shaft alone, ignoring the filled head's triangle --
        # a deliberate simplification (also made in editor's own
        # eraser hit-testing) rather than reconstructing the head's exact
        # geometry a second time here; the head sits at the shaft's end
        # and the tolerance already gives a click near it plenty of slack.
        path = QPainterPath()
        path.moveTo(self.start)
        path.lineTo(self.end)
        return self._stroke_hit_test(path, point)
