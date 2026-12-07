"""What is measured, drawn over the screen."""

from __future__ import annotations

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen

from snipux.design import tokens
from snipux.frozen.chip import chip_size, paint_chip

_TICK = 6
_OFFSET = 18
# Over anything: a line of the accent on a wider dark one.
_OUTLINE = QColor(0, 0, 0, 150)


def paint_cross(
    painter: QPainter, reach: QRectF, at: QPointF, said: str, inside: QRectF
) -> None:
    """How far `reach` goes either way through `at`."""
    lines = [
        QLineF(reach.left(), at.y(), reach.right(), at.y()),
        QLineF(at.x(), reach.top(), at.x(), reach.bottom()),
    ]
    for x in (reach.left(), reach.right()):
        lines.append(QLineF(x, at.y() - _TICK, x, at.y() + _TICK))
    for y in (reach.top(), reach.bottom()):
        lines.append(QLineF(at.x() - _TICK, y, at.x() + _TICK, y))
    # Spread over two pixels, a line this thin is not the colour it is.
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    for pen in _pens():
        painter.setPen(pen)
        painter.drawLines(lines)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    _say_beside(painter, at, said, inside)


def paint_box(painter: QPainter, box: QRectF, said: str, inside: QRectF) -> None:
    fill = QColor(tokens.Color.ACCENT)
    fill.setAlphaF(0.12)
    painter.fillRect(box, fill)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for pen in _pens():
        painter.setPen(pen)
        painter.drawRect(box)
    _say_beside(painter, box.bottomRight(), said, inside)


def _pens() -> tuple[QPen, QPen]:
    return QPen(_OUTLINE, 3), QPen(QColor(tokens.Color.ACCENT), 1)


def _say_beside(painter: QPainter, at: QPointF, said: str, inside: QRectF) -> None:
    """Below and to the right, or on the other side of it where that is off
    the screen: over what is being measured, it would hide it."""
    size = chip_size(said, mono=True)
    x = at.x() + _OFFSET + size.width() / 2
    if x + size.width() / 2 > inside.right():
        x = at.x() - _OFFSET - size.width() / 2
    y = at.y() + _OFFSET + size.height() / 2
    if y + size.height() / 2 > inside.bottom():
        y = at.y() - _OFFSET - size.height() / 2
    paint_chip(painter, QPointF(x, y), said, tokens.Color.ACCENT, mono=True, inside=inside)
