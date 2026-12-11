"""The rope: sagging from peg to peg."""

from __future__ import annotations

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen

from .metrics import ROPE, ROPE_SAG, ROPE_W

_PAST = 400     # how far it runs on past the first peg


def paint_rope(painter: QPainter, pegs: list[QPointF], width: int, top: float) -> None:
    """Through `pegs`, left to right, and off both sides of `width`. With none
    it hangs across at `top`."""
    painter.setBrush(Qt.BrushStyle.NoBrush)
    pen = QPen(QColor(ROPE), ROPE_W)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.strokePath(_path(pegs, width, top), pen)


def _path(pegs: list[QPointF], width: int, top: float) -> QPainterPath:
    if not pegs:
        path = QPainterPath(QPointF(0, top))
        path.quadTo(QPointF(width / 2, top + 4 * ROPE_SAG), QPointF(width, top))
        return path
    at = QPointF(min(0.0, pegs[0].x()) - _PAST, top)
    path = QPainterPath(at)
    for peg in pegs:
        between = QPointF((at.x() + peg.x()) / 2, max(at.y(), peg.y()) + ROPE_SAG)
        path.quadTo(between, peg)
        at = peg
    path.quadTo(
        QPointF(at.x() + 300, at.y() + ROPE_SAG),
        QPointF(max(at.x() + 800, width + _PAST), at.y() - 10),
    )
    return path
