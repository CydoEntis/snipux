"""The freehand marks: pen and highlighter."""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPen, QPolygonF

from snipux import design

from .base import Shape


def polyline_path(points: list[QPointF]) -> QPainterPath | None:
    """A QPainterPath tracing `points` as connected line segments, or None
    if there are fewer than two to connect -- shared by Pen/Highlighter's
    hit_test, which both stroke a plain polyline the same way their draw()
    does.
    """
    if len(points) < 2:
        return None
    path = QPainterPath()
    path.moveTo(points[0])
    for point in points[1:]:
        path.lineTo(point)
    return path


@dataclass
class Pen(Shape):
    """Freehand stroke, fully opaque. An ordered list of image-pixel points."""

    points: list[QPointF] = field(default_factory=list)

    def draw(self, painter: QPainter) -> None:
        if len(self.points) < 2:
            return
        painter.setPen(self._pen())
        painter.drawPolyline(QPolygonF(self.points))

    def hit_test(self, point: QPointF) -> bool:
        path = polyline_path(self.points)
        return path is not None and self._stroke_hit_test(path, point)


@dataclass
class Highlighter(Shape):
    """Freehand stroke at reduced opacity and widened relative to `Pen`.

    Per docs/design/overlay-redesign.md's "Drawing": stroke x
    `Metric.HIGHLIGHT_MULT` at `Metric.HIGHLIGHT_ALPHA`, painted as a single
    stroked path (one `drawPolyline` call with round caps/joins from
    `_pen()`) rather than per-segment strokes, which is what keeps
    overlapping segments of the same sweep from double-darkening at the
    alpha this class paints at.

    Sets/restores opacity immediately around its own draw() so opacity never
    bleeds into shapes drawn after it in the same render() pass.
    """

    points: list[QPointF] = field(default_factory=list)
    # The lines of text the sweep snapped to (`snipux.textsnap`), in the same
    # space as `points`. When there are any they are the mark, and `points`
    # is only the gesture that found them.
    bands: list[QRectF] = field(default_factory=list)

    def _pen(self) -> QPen:
        pen = super()._pen()
        pen.setWidthF(self._scaled(self.stroke_width * design.tokens.Metric.HIGHLIGHT_MULT))
        return pen

    def _band_path(self) -> QPainterPath:
        radius = self._scaled(design.tokens.Metric.HIGHLIGHT_BAND_RADIUS)
        path = QPainterPath()
        # Winding, not the default odd-even: under odd-even the part where two
        # bands overlap counts as outside both, and is left unpainted.
        path.setFillRule(Qt.FillRule.WindingFill)
        for band in self.bands:
            path.addRoundedRect(band, radius, radius)
        # One outline round every band, so two that touch are filled once
        # and do not double-darken where they meet, as the polyline's single
        # stroke does not.
        return path.simplified()

    def draw(self, painter: QPainter) -> None:
        # save()/restore(), not setOpacity(1.0) on the way out: resetting to
        # 1.0 asserts what the painter's opacity *was*, and a caller that had
        # set its own -- `Watermark.paint` multiplies into one -- lost it for
        # every shape drawn after the first highlighter. Restoring hands back
        # whatever was there, which is what this docstring already claimed.
        if len(self.points) < 2 and not self.bands:
            return
        painter.save()
        try:
            painter.setOpacity(
                painter.opacity() * design.tokens.Metric.HIGHLIGHT_ALPHA
            )
            if self.bands:
                painter.fillPath(self._band_path(), self.colour)
            else:
                painter.setPen(self._pen())
                painter.drawPolyline(QPolygonF(self.points))
        finally:
            painter.restore()

    def hit_test(self, point: QPointF) -> bool:
        if self.bands:
            return self._band_path().contains(point) or any(
                band.adjusted(
                    -self.HIT_TOLERANCE, -self.HIT_TOLERANCE, self.HIT_TOLERANCE, self.HIT_TOLERANCE
                ).contains(point)
                for band in self.bands
            )
        # Reuses this class's own _pen() override (stroke x HIGHLIGHT_MULT)
        # via _stroke_hit_test, so the hit region matches the wider stroke
        # actually painted, not the narrower Pen-sized one.
        path = polyline_path(self.points)
        return path is not None and self._stroke_hit_test(path, point)
