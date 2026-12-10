"""The glyphs on the style popover's click-through buttons: each is the state
it stands for."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPen

from snipux import design

from .cyclesteps import cycle_step


def snap_glyph(painter: QPainter, centre: QPointF, state: str) -> None:
    """Two lines of type with a highlight fitted over the top one, or a
    loose freehand swash over them when the sweep is left as drawn.
    """
    metric = design.tokens.BarMetric
    glyph = design.bar_color("CYCLE_GLYPH")
    half = metric.SNAP_GLYPH_W / 2
    top_y = centre.y() - metric.SNAP_GLYPH_LINE_GAP / 2
    bottom_y = centre.y() + metric.SNAP_GLYPH_LINE_GAP / 2
    if state == "text":
        band = QRectF(0, 0, metric.SNAP_GLYPH_W + 2, metric.SNAP_GLYPH_BAND_H)
        band.moveCenter(QPointF(centre.x(), top_y))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(design.bar_color("CYCLE_GLYPH_WASH"))
        painter.drawRoundedRect(band, 2, 2)
    pen = QPen(glyph, metric.DASH_GLYPH_STROKE)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawLine(QPointF(centre.x() - half, top_y), QPointF(centre.x() + half, top_y))
    painter.drawLine(
        QPointF(centre.x() - half, bottom_y), QPointF(centre.x() + half * 0.4, bottom_y)
    )
    if state != "text":
        swash = QPainterPath(QPointF(centre.x() - half, top_y + 2))
        swash.cubicTo(
            QPointF(centre.x() - half * 0.3, top_y - 5),
            QPointF(centre.x() + half * 0.3, bottom_y + 3),
            QPointF(centre.x() + half, top_y - 1),
        )
        wash = QPen(design.bar_color("CYCLE_GLYPH_WASH"), metric.SNAP_GLYPH_BAND_H - 2)
        wash.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(wash)
        painter.drawPath(swash)


def fill_glyph(painter: QPainter, centre: QPointF, state: str) -> None:
    """A small box drawn the way the state fills a shape: an outline, a
    solid box, or an outline round a wash.
    """
    metric = design.tokens.BarMetric
    box = QRectF(0, 0, metric.FILL_GLYPH_W, metric.FILL_GLYPH_H)
    box.moveCenter(centre)
    radius = metric.FILL_GLYPH_RADIUS
    glyph = design.bar_color("CYCLE_GLYPH")
    if state != "outline":
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(
            glyph if state == "filled" else design.bar_color("CYCLE_GLYPH_WASH")
        )
        painter.drawRoundedRect(box, radius, radius)
    if state != "filled":
        border = metric.FILL_GLYPH_BORDER
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(glyph, border))
        # Inside the box, as a CSS border is.
        half = border / 2
        inner = max(radius - half, 0)
        painter.drawRoundedRect(box.adjusted(half, half, -half, -half), inner, inner)


def dash_glyph(painter: QPainter, centre: QPointF, state: str) -> None:
    """A short line in the state's own dash pattern."""
    metric = design.tokens.BarMetric
    width = metric.DASH_GLYPH_STROKE
    pen = QPen(design.bar_color("CYCLE_GLYPH"), width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    (_name, pattern, _label), _next = cycle_step(design.tokens.DASH_CYCLE, state)
    if pattern:
        # The spec's SVG dash array is in pixels, a QPen's in widths.
        pen.setDashPattern([length / width for length in pattern])
    painter.setPen(pen)
    half = metric.DASH_GLYPH_W / 2
    painter.drawLine(
        QPointF(centre.x() - half, centre.y()), QPointF(centre.x() + half, centre.y())
    )
