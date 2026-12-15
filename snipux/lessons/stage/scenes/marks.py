"""What appears on the make-believe screen once the pointer has done its
part: a mark drawn, a secret blacked out, a measurement. `k` is how far it
has got, 0 to 1."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF

from snipux.design import tokens
from snipux.i18n import tr
from snipux.winchrome import ui_font

from ..desk import BUTTON, FIELDS, IMAGE, LINES, SECRETS
from ..pointer import span
from .base import label

INK = QColor(tokens.INK_SWATCHES[1][1])
ARROW_FROM, ARROW_TO = QPointF(240, 206), QPointF(312, 132)
NUMBER_SPOTS = (QPointF(252, 66), QPointF(300, 151), QPointF(300, 201))
BLUR_FROM, BLUR_TO = FIELDS[0].topLeft(), FIELDS[0].bottomRight()
SCRIBBLE_CENTRE = BUTTON.center()


def arrow(painter: QPainter, k: float) -> None:
    if k <= 0:
        return
    tip = ARROW_FROM + (ARROW_TO - ARROW_FROM) * k
    painter.setPen(QPen(INK, 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawLine(ARROW_FROM, tip)
    angle = math.atan2(tip.y() - ARROW_FROM.y(), tip.x() - ARROW_FROM.x())
    head = QPolygonF([tip] + [
        tip - QPointF(math.cos(angle + side) * 15, math.sin(angle + side) * 15)
        for side in (0.45, -0.45)
    ])
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(INK)
    painter.drawPolygon(head)


def numbers(painter: QPainter, k: float) -> None:
    for index, spot in enumerate(NUMBER_SPOTS):
        numbers_at(painter, spot, str(index + 1), span(k, index / 3, index / 3 + 0.25))


def blur(painter: QPainter, k: float) -> None:
    """Frosted glass over the password, as wide as the drag has got."""
    if k <= 0:
        return
    covered = QRectF(BLUR_FROM, QPointF(BLUR_FROM.x() + FIELDS[0].width() * k, BLUR_TO.y()))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(214, 218, 226, 245))
    painter.drawRoundedRect(covered, 4, 4)
    for index in range(int(covered.width() // 14)):
        tint = QColor(160, 168, 180, 70 if index % 2 else 40)
        painter.setBrush(tint)
        painter.drawEllipse(QPointF(covered.left() + 8 + index * 14, covered.center().y()), 9, 6)


def secrets(painter: QPainter, k: float) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(12, 12, 14, round(255 * k)))
    for secret in SECRETS:
        painter.drawRect(secret.adjusted(-3, -3, 3, 3))


def copied(painter: QPainter, k: float, centre: QPointF) -> None:
    label(painter, tr("Copied"), centre, min(1.0, k * 3) * (1 - span(k, 0.85, 1.0)))


def ruler(painter: QPainter, k: float) -> None:
    if k <= 0:
        return
    accent = QColor(tokens.Color.ACCENT)
    painter.setPen(QPen(accent, 1.4))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    width = IMAGE.width() * k
    y = IMAGE.bottom() + 10
    painter.drawLine(QPointF(IMAGE.left(), y), QPointF(IMAGE.left() + width, y))
    for x in (IMAGE.left(), IMAGE.left() + width):
        painter.drawLine(QPointF(x, y - 5), QPointF(x, y + 5))
    painter.drawRect(QRectF(IMAGE.topLeft(), QPointF(IMAGE.left() + width, IMAGE.bottom())))
    size = f"{round(width * 2)} × {round(IMAGE.height() * 2)}"
    label(painter, size, QPointF(IMAGE.left() + width / 2, IMAGE.center().y()), span(k, 0.2, 0.4))


def scribble(painter: QPainter, k: float) -> None:
    """A loop drawn round the page's button, as a live pen does."""
    if k <= 0:
        return
    path = QPainterPath()
    steps = max(2, int(60 * k))
    for index in range(steps + 1):
        turn = 2 * math.pi * 1.1 * index / 60 - math.pi / 2
        point = SCRIBBLE_CENTRE + QPointF(math.cos(turn) * 66, math.sin(turn) * 24)
        path.moveTo(point) if index == 0 else path.lineTo(point)
    painter.setPen(QPen(INK, 3.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(path)


def read_words(painter: QPainter, k: float) -> QRectF:
    """The box dragged round the page's lines of text, as far as it has got."""
    whole = QRectF(LINES[0].topLeft(), LINES[-1].bottomRight()).adjusted(-6, -6, 6, 6)
    box = QRectF(whole.topLeft(), whole.topLeft() + (whole.bottomRight() - whole.topLeft()) * k)
    accent = QColor(tokens.Color.ACCENT)
    painter.setPen(QPen(accent, 1.5))
    fill = QColor(accent)
    fill.setAlphaF(0.18)
    painter.setBrush(fill)
    painter.drawRect(box)
    return whole


def guide_step(painter: QPainter, k: float) -> None:
    """A guide's numbered picture taken at the click."""
    if k <= 0:
        return
    flash = QColor(255, 255, 255, round(120 * (1 - span(k, 0.0, 0.3))))
    painter.fillRect(QRectF(0, 0, 640, 300), flash)
    numbers_at(painter, BUTTON.topLeft() + QPointF(-6, -6), "1", span(k, 0.1, 0.35))


def numbers_at(painter: QPainter, spot: QPointF, text: str, grow: float) -> None:
    if grow <= 0:
        return
    painter.setPen(QPen(QColor("#ffffff"), 1.5))
    painter.setBrush(INK)
    painter.drawEllipse(spot, 11 * grow, 11 * grow)
    painter.setFont(ui_font(10, 700))
    painter.setPen(QColor("#ffffff"))
    painter.drawText(QRectF(spot.x() - 11, spot.y() - 11, 22, 22), Qt.AlignmentFlag.AlignCenter, text)
