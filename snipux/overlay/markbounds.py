"""Where a mark can paint."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF

from snipux import design
from snipux.shapes import Callout, Highlighter, Pen, Shape, Spotlight, StepMarker, Text


def mark_bounds(shape: Shape) -> QRectF | None:
    """Everything `shape` can paint on, in its own space, or None for a
    mark that shows everywhere.

    Taken from the mark's own points, widened by what it paints around
    them, so it errs toward too large: the question it answers is only ever
    whether ink is certainly out of sight. Dispatches on field name, as
    `shapes.transformed` does.
    """
    if isinstance(shape, Spotlight):
        # Dims everything outside its own rect.
        return None
    if isinstance(shape, Text):
        return QRectF(shape.chip_rect())
    if isinstance(shape, Callout):
        # Its body opens beside the drag, not inside it.
        ring = design.tokens.Metric.TEXT_LABEL_RING_W
        return shape.outline().boundingRect().adjusted(-ring, -ring, ring, ring)
    reach = shape.stroke_width
    if hasattr(shape, "points"):
        xs = [point.x() for point in shape.points]
        ys = [point.y() for point in shape.points]
        bounds = QRectF()
        if xs:
            bounds = QRectF(QPointF(min(xs), min(ys)), QPointF(max(xs), max(ys)))
        for band in getattr(shape, "bands", None) or ():
            bounds = bounds.united(band)
        if isinstance(shape, Highlighter):
            reach *= design.tokens.Metric.HIGHLIGHT_MULT
        elif isinstance(shape, Pen):
            reach = shape.drawn_width() + 1
    elif hasattr(shape, "start") and hasattr(shape, "end"):
        bounds = QRectF(shape.start, shape.end).normalized()
    else:
        bounds = QRectF(shape.point, shape.point)
        reach = getattr(shape, "diameter", 2 * StepMarker.RADIUS) / 2
    # At least a pixel: a rect with no width intersects nothing.
    reach = max(reach, 1.0)
    return bounds.adjusted(-reach, -reach, reach, reach)
