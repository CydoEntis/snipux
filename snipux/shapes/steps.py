"""The numbered step badge, and which number the next one gets."""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen

from snipux import design

from .base import Shape


@dataclass
class StepMarker(Shape):
    """A filled numbered badge — a click, not a drag.

    `number` is assigned once, by `next_step_number()` below, at the point
    the badge is created — never recomputed afterwards. `render()` just
    paints whatever `number` this instance already carries. That is what
    makes "delete step 2, and 1/3 keep their own numbers"
    (docs/design/overlay-redesign.md's "Drawing": "does not renumber after
    a delete, matches the prototype") fall out for free: there is no
    list-order recomputation left anywhere to disagree with a badge's
    original number.

    Ring and numeral style come from tokens.py. `diameter` is `STEP_D` unless
    the image editor's size slider says otherwise; it never follows
    `stroke_width`, since a step counter that grew with the pen would be a
    strange reading experience. All of it goes through `_scaled`, so an
    export from a scaled monitor shows the badge the size it was.
    """

    # Qt has no per-shape blur outside a QGraphicsScene (see tokens.Shadow's
    # own docstring, which is about widget-level chrome, not ink flattened
    # onto a QImage) -- so the "soft drop shadow" the design calls for is
    # faked with a handful of concentric, decreasingly-opaque circles rather
    # than pulling in a blur dependency for one shape.
    _SHADOW_LAYERS = 4
    _SHADOW_OFFSET_Y = 3.0
    _SHADOW_SPREAD = 5.0
    _SHADOW_MAX_ALPHA = 0.30

    BADGE_TEXT_COLOUR = QColor(design.tokens.Color.ACCENT_FG)
    # Exposed as a class attribute (not just inlined in _rect()) so callers
    # outside this module -- editor's eraser hit-testing chief among
    # them -- can hit-test the exact same circle draw() paints without
    # re-deriving it from tokens.py themselves.
    RADIUS = design.tokens.Metric.STEP_D / 2

    point: QPointF = field(default_factory=QPointF)
    number: int = 0
    diameter: float = design.tokens.Metric.STEP_D

    def _font(self) -> QFont:
        size, weight = design.tokens.Font.STEP_BADGE
        size = size * self.diameter / design.tokens.Metric.STEP_D
        font = QFont()
        font.setPixelSize(max(1, round(self._scaled(size))))
        font.setWeight(QFont.Weight(weight))
        return font

    def _rect(self) -> QRectF:
        radius = self._scaled(self.diameter / 2)
        return QRectF(
            self.point.x() - radius, self.point.y() - radius, radius * 2, radius * 2
        )

    def _draw_shadow(self, painter: QPainter, rect: QRectF) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        for layer in range(self._SHADOW_LAYERS, 0, -1):
            # Outermost layer first (biggest, faintest) so each inner layer
            # paints over it rather than the reverse -- otherwise a fainter
            # outer ellipse would be visible on top of a stronger inner one.
            grown = self._scaled(self._SHADOW_SPREAD * layer / self._SHADOW_LAYERS)
            alpha = self._SHADOW_MAX_ALPHA * (1 - (layer - 1) / self._SHADOW_LAYERS)
            shadow_colour = QColor(0, 0, 0)
            shadow_colour.setAlphaF(alpha)
            painter.setBrush(shadow_colour)
            painter.drawEllipse(
                rect.adjusted(-grown, -grown, grown, grown).translated(
                    0, self._scaled(self._SHADOW_OFFSET_Y)
                )
            )

    def draw(self, painter: QPainter) -> None:
        rect = self._rect()

        self._draw_shadow(painter, rect)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self.colour)
        painter.drawEllipse(rect)

        ring_pen = QPen(QColor(design.tokens.Color.STEP_RING))
        ring_pen.setWidthF(self._scaled(design.tokens.Metric.STEP_RING_W))
        painter.setPen(ring_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(rect)

        painter.setPen(QPen(self.BADGE_TEXT_COLOUR))
        painter.setFont(self._font())
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, str(self.number))

    def hit_test(self, point: QPointF) -> bool:
        # The badge's filled area is generous enough that no extra
        # HIT_TOLERANCE is needed.
        radius = self._scaled(self.diameter / 2)
        path = QPainterPath()
        path.addEllipse(self.point, radius, radius)
        return path.contains(point)


def next_step_number(shapes: list[Shape], start: int = 1) -> int:
    """The number a newly placed `StepMarker` should get: one higher than
    the highest already in `shapes`, and never under `start`.

    Callers (`Canvas.mousePressEvent` in editor) assign this once, at
    creation, and never touch `.number` again — see `StepMarker`'s own
    docstring for why that is what keeps surviving badges' numbers stable
    after an earlier one is deleted.
    """
    numbers = [shape.number for shape in shapes if isinstance(shape, StepMarker)]
    return max(start, max(numbers, default=0) + 1)
