"""The symbol stamps, as vector paths on a 24-unit square.

Drawn from paths rather than from a font, so a check mark is the same check
mark on every machine and in every export, and so a test of it never depends
on which fonts are installed. Each symbol is a `body` -- filled in the mark's
colour and outlined -- and, for the ones that carry a sign inside a shape (the
warning triangle, the question and info circles), a `sign` painted over it in
the outline's colour.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainterPath, QPainterPathStroker, QPolygonF

# The side of the square every path below is drawn on.
GRID = 24.0


@dataclass(frozen=True)
class SymbolPaths:
    body: QPainterPath
    sign: QPainterPath = field(default_factory=QPainterPath)


def _polygon(*points: tuple[float, float]) -> QPainterPath:
    path = QPainterPath()
    path.addPolygon(QPolygonF([QPointF(x, y) for x, y in points]))
    path.closeSubpath()
    return path


def _circle(x: float, y: float, radius: float) -> QPainterPath:
    path = QPainterPath()
    path.addEllipse(QPointF(x, y), radius, radius)
    return path


def _bar(x: float, y: float, width: float, height: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(QRectF(x, y, width, height), width / 2, width / 2)
    return path


def _check() -> SymbolPaths:
    return SymbolPaths(_polygon((2, 13), (5.2, 9.8), (9.4, 14), (18.8, 4.6), (22, 7.8), (9.4, 20.4)))


def _cross() -> SymbolPaths:
    return SymbolPaths(_polygon(
        (2.5, 5.8), (5.8, 2.5), (12, 8.7), (18.2, 2.5), (21.5, 5.8), (15.3, 12),
        (21.5, 18.2), (18.2, 21.5), (12, 15.3), (5.8, 21.5), (2.5, 18.2), (8.7, 12),
    ))


def _star() -> SymbolPaths:
    # Five points out at 11 units, five in at 4.6: the inner radius a
    # regular star's lines cross at, rounded.
    points = []
    for index in range(10):
        radius = 11.0 if index % 2 == 0 else 4.6
        angle = -math.pi / 2 + index * math.pi / 5
        points.append((12 + radius * math.cos(angle), 12.8 + radius * math.sin(angle)))
    return SymbolPaths(_polygon(*points))


def _warning() -> SymbolPaths:
    sign = _bar(10.8, 8.2, 2.4, 7.4)
    sign.addPath(_circle(12, 18.3, 1.45))
    return SymbolPaths(_polygon((12, 2), (23, 21.5), (1, 21.5)), sign)


def _question() -> SymbolPaths:
    # The hook is a centre line stroked into an outline, which is what keeps
    # it a path rather than a character.
    hook = QPainterPath()
    hook.arcMoveTo(QRectF(8.4, 5.2, 7.2, 7.2), 160)
    hook.arcTo(QRectF(8.4, 5.2, 7.2, 7.2), 160, -250)
    hook.lineTo(12, 14.2)
    stroker = QPainterPathStroker()
    stroker.setWidth(2.5)
    stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
    stroker.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    sign = stroker.createStroke(hook)
    sign.addPath(_circle(12, 18, 1.5))
    return SymbolPaths(_circle(12, 12, 11), sign.simplified())


def _info() -> SymbolPaths:
    sign = _bar(10.8, 10, 2.4, 8.4)
    sign.addPath(_circle(12, 6.8, 1.55))
    return SymbolPaths(_circle(12, 12, 11), sign)


def _heart() -> SymbolPaths:
    path = QPainterPath(QPointF(12, 21.5))
    path.cubicTo(5, 16, 1.5, 12.3, 1.5, 7.8)
    path.cubicTo(1.5, 4.6, 4, 2.5, 7, 2.5)
    path.cubicTo(9.2, 2.5, 11, 3.8, 12, 5.6)
    path.cubicTo(13, 3.8, 14.8, 2.5, 17, 2.5)
    path.cubicTo(20, 2.5, 22.5, 4.6, 22.5, 7.8)
    path.cubicTo(22.5, 12.3, 19, 16, 12, 21.5)
    path.closeSubpath()
    return SymbolPaths(path)


def _thumbs_up() -> SymbolPaths:
    hand = QPainterPath(QPointF(8, 11))
    hand.lineTo(11.4, 4.2)
    hand.cubicTo(12, 2.6, 14.9, 2.8, 14.9, 4.8)
    hand.lineTo(14.2, 9)
    hand.lineTo(20, 9)
    hand.cubicTo(21.6, 9, 22.6, 10.4, 22.2, 12)
    hand.lineTo(20.5, 19.6)
    hand.cubicTo(20.2, 20.7, 19.3, 21.2, 18.3, 21.2)
    hand.lineTo(8, 21.2)
    hand.closeSubpath()
    hand.addRoundedRect(QRectF(2, 10.2, 4.6, 11), 1.2, 1.2)
    return SymbolPaths(hand)


def _pointer() -> SymbolPaths:
    return SymbolPaths(_polygon(
        (5, 1.5), (5, 19.5), (9.3, 15.6), (12.2, 22.2), (15.4, 20.8), (12.5, 14.4), (18.3, 14.2),
    ))


SYMBOLS = {
    "check": _check,
    "cross": _cross,
    "star": _star,
    "warning": _warning,
    "question": _question,
    "info": _info,
    "heart": _heart,
    "thumbsup": _thumbs_up,
    "pointer": _pointer,
}

_BUILT: dict[str, SymbolPaths] = {}


def symbol_paths(kind: str) -> SymbolPaths:
    """`kind`'s paths, on the `GRID` square. Built once each: a stamp is
    repainted on every frame of a drag."""
    built = _BUILT.get(kind)
    if built is None:
        built = _BUILT[kind] = SYMBOLS[kind]()
    return built
