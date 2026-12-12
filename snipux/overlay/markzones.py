"""Where on a mark a press takes hold of it. Window-local logical pixels."""

from __future__ import annotations

import math
from collections.abc import Sequence

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QPainterPath, QPainterPathStroker

from snipux import design, markedit, shapes

# How near a stroke or an outline a press takes it.
REACH = 8.0
HANDLE_REACH = 8.0
_ROUND_THE_EDGE = ("nw", "ne", "sw", "se", "start", "end")


def handles(mark: shapes.Shape) -> dict[str, QPointF]:
    """The points the overlay reshapes `mark` by: a box's corners, or each
    end of a line. Its edges' midpoints are left to dragging the mark."""
    return {
        name: point
        for name, point in markedit.handles(mark).items()
        if name in _ROUND_THE_EDGE
    }


def handle_at(mark: shapes.Shape, pos: QPointF) -> str | None:
    for name, point in handles(mark).items():
        if abs(point.x() - pos.x()) <= HANDLE_REACH and abs(point.y() - pos.y()) <= HANDLE_REACH:
            return name
    return None


def grab_at(marks: Sequence[shapes.Shape], pos: QPointF) -> shapes.Shape | None:
    """The topmost mark whose grab zone `pos` is in: what a press takes with
    any tool in hand."""
    return next((mark for mark in reversed(marks) if grabs(mark, pos)), None)


def body_at(marks: Sequence[shapes.Shape], pos: QPointF) -> shapes.Shape | None:
    """The mark a press takes with Move: one grabbed there, or else the
    topmost whose bounds hold `pos`."""
    return grab_at(marks, pos) or next(
        (mark for mark in reversed(marks) if markedit.bounds(mark).contains(pos)), None
    )


def grabs(mark: shapes.Shape, pos: QPointF) -> bool:
    """Whether `pos` is in `mark`'s grab zone. An outline and a blur are held
    by the edge only, so their insides stay free to draw in."""
    if isinstance(mark, shapes.StepMarker):
        away = pos - mark.point
        return math.hypot(away.x(), away.y()) <= mark.diameter / 2 + 3
    if isinstance(mark, (shapes.Pen, shapes.Highlighter)):
        return _on_stroke(mark, pos)
    if isinstance(mark, (shapes.Line, shapes.Arrow)):
        reach = max(REACH, mark.stroke_width / 2 + 5)
        return _distance(pos, mark.start, mark.end) <= reach
    if isinstance(mark, (shapes.Rectangle, shapes.Ellipse)):
        return _on_shape(mark, pos)
    if isinstance(mark, (shapes.Blur, shapes.Pixelate)):
        return _on_edge(_box_path(mark), pos, REACH)
    if isinstance(mark, shapes.Callout):
        return mark.outline().contains(pos) or _on_edge(mark.outline(), pos, REACH)
    # A label, a stamp, a blackout or a spotlight: all of it.
    return markedit.bounds(mark).adjusted(-2, -2, 2, 2).contains(pos)


def _on_stroke(mark: shapes.Pen | shapes.Highlighter, pos: QPointF) -> bool:
    if getattr(mark, "bands", None):
        return any(band.adjusted(-4, -4, 4, 4).contains(pos) for band in mark.bands)
    width = mark.stroke_width
    if isinstance(mark, shapes.Highlighter):
        width *= design.tokens.Metric.HIGHLIGHT_MULT
    reach = max(REACH, width / 2 + 4)
    return any(
        _distance(pos, start, end) <= reach
        for start, end in zip(mark.points, mark.points[1:])
    )


def _on_shape(mark: shapes.Rectangle | shapes.Ellipse, pos: QPointF) -> bool:
    if isinstance(mark, shapes.Ellipse):
        path = QPainterPath()
        path.addEllipse(QRectF(mark.start, mark.end).normalized())
    else:
        path = _box_path(mark)
    reach = max(REACH, mark.stroke_width / 2 + 5)
    if mark.fill != "outline" and path.contains(pos):
        return True
    return _on_edge(path, pos, reach)


def _box_path(mark: shapes.Shape) -> QPainterPath:
    path = QPainterPath()
    path.addRect(QRectF(mark.start, mark.end).normalized())
    return path


def _on_edge(path: QPainterPath, pos: QPointF, reach: float) -> bool:
    stroker = QPainterPathStroker()
    stroker.setWidth(reach * 2)
    return stroker.createStroke(path).contains(pos)


def _distance(pos: QPointF, start: QPointF, end: QPointF) -> float:
    along = end - start
    length = along.x() ** 2 + along.y() ** 2
    share = 0.0
    if length:
        away = pos - start
        share = max(0.0, min(1.0, (away.x() * along.x() + away.y() * along.y()) / length))
    nearest = start + along * share
    return math.hypot(pos.x() - nearest.x(), pos.y() - nearest.y())
