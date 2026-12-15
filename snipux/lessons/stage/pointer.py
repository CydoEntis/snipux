"""The pointer that acts a lesson out: where it is at each moment of the
loop, when it presses, and how it and its clicks are drawn.

Time is the loop's own, 0 to 1. Points are in scene units.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen

from snipux.design import tokens

# How long the pointer rests where it arrived before setting off again.
_REST = 0.05
_RIPPLE = 0.16
_RIPPLE_RADIUS = 22
_ARROW = (
    (0, 0), (0, 17), (4.5, 13), (7.6, 20), (10.2, 18.9), (7.2, 12.4), (12.6, 12.4),
)


@dataclass(frozen=True)
class Move:
    """The pointer arrives at `to` by `at`. `press` clicks once it is there;
    `drag` holds the button down on the way."""

    at: float
    to: QPointF
    press: bool = False
    drag: bool = False


def ease(k: float) -> float:
    k = min(1.0, max(0.0, k))
    return k * k * (3 - 2 * k)


def span(t: float, start: float, end: float) -> float:
    """How far through `start`..`end` the loop is at `t`, eased, 0 to 1."""
    return ease((t - start) / (end - start)) if end > start else float(t >= end)


def where(moves: list[Move], t: float) -> tuple[QPointF, bool]:
    """The pointer's place at `t`, and whether its button is down."""
    if not moves:
        return QPointF(), False
    if t <= moves[0].at:
        return moves[0].to, False
    for before, after in zip(moves, moves[1:]):
        leave = min(before.at + _REST, after.at)
        if t < leave:
            return before.to, before.press and t < before.at + _REST * 0.6
        if t < after.at:
            k = span(t, leave, after.at)
            point = before.to + (after.to - before.to) * k
            return point, after.drag
    last = moves[-1]
    return last.to, last.press and t < last.at + _REST * 0.6


def paint(painter: QPainter, moves: list[Move], t: float) -> None:
    """Its clicks' ripples, then the pointer over them."""
    for move in moves:
        if move.press and move.at <= t < move.at + _RIPPLE:
            _ripple(painter, move.to, (t - move.at) / _RIPPLE)
    point, down = where(moves, t)
    _arrow(painter, point, down)


def ring(painter: QPainter, rect: QRectF, strength: float) -> None:
    """A glow around the control the pointer is heading for."""
    if strength <= 0:
        return
    accent = QColor(tokens.Color.ACCENT)
    accent.setAlphaF(0.95 * strength)
    painter.setPen(QPen(accent, 2))
    fill = QColor(tokens.Color.ACCENT)
    fill.setAlphaF(0.16 * strength)
    painter.setBrush(fill)
    painter.drawRoundedRect(rect.adjusted(-3, -3, 3, 3), 8, 8)


def _ripple(painter: QPainter, centre: QPointF, k: float) -> None:
    colour = QColor(tokens.Color.ACCENT)
    colour.setAlphaF(0.55 * (1 - k))
    painter.setPen(QPen(colour, 2.5))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    radius = 6 + _RIPPLE_RADIUS * k
    painter.drawEllipse(centre, radius, radius)


def _arrow(painter: QPainter, tip: QPointF, down: bool) -> None:
    scale = 0.9 if down else 1.0
    path = QPainterPath(tip)
    for x, y in _ARROW[1:]:
        path.lineTo(tip + QPointF(x, y) * scale)
    path.closeSubpath()
    shadow = path.translated(1.2, 1.6)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(0, 0, 0, 70))
    painter.drawPath(shadow)
    painter.setPen(QPen(QColor("#111318"), 1.2))
    painter.setBrush(QColor("#ffffff"))
    painter.drawPath(path)
