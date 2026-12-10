"""A few words in a dark pill, readable over anything."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter

from snipux import design

_FONT_PX = 13
_PAD_H, _PAD_V = 12, 7


def chip_font(*, mono: bool = False) -> QFont:
    families = design.font_families()
    font = QFont(families.mono if mono else families.ui)
    font.setPixelSize(_FONT_PX)
    font.setWeight(QFont.Weight(600))
    return font


def chip_size(text: str, *, mono: bool = False) -> QSizeF:
    metrics = QFontMetricsF(chip_font(mono=mono))
    return QSizeF(
        metrics.horizontalAdvance(text) + 2 * _PAD_H, metrics.height() + 2 * _PAD_V
    )


def paint_chip(
    painter: QPainter,
    centre: QPointF,
    text: str,
    colour: str,
    *,
    mono: bool = False,
    inside: QRectF | None = None,
) -> QRectF:
    """Where it was put: around `centre`, or as near that as is `inside`."""
    size = chip_size(text, mono=mono)
    rect = QRectF(
        centre - QPointF(size.width() / 2, size.height() / 2), size
    )
    if inside is not None:
        rect.moveLeft(max(inside.left(), min(rect.left(), inside.right() - rect.width())))
        rect.moveTop(max(inside.top(), min(rect.top(), inside.bottom() - rect.height())))
    ground = QColor(design.tokens.Win.WINDOW_BG)
    ground.setAlphaF(0.94)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(ground)
    painter.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
    painter.setFont(chip_font(mono=mono))
    painter.setPen(QColor(colour))
    painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), text)
    return rect
