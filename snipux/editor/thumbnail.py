"""A file's picture in the strip, and what is painted on it."""

from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFontMetrics, QImage, QPainter

from ..winchrome import ui_font


def fitted(image: QImage, box: QSize, ratio: float) -> QImage:
    """`image` filling `box` (logical pixels) on a screen of `ratio`, the
    overhang cut off evenly. A small snip is shown at its own size, not blown
    up."""
    pixels = QSize(round(box.width() * ratio), round(box.height() * ratio))
    if image.width() <= pixels.width() and image.height() <= pixels.height():
        small = image.copy()
        small.setDevicePixelRatio(ratio)
        return small
    filled = image.scaled(
        pixels,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    cut = filled.copy(
        max(0, (filled.width() - pixels.width()) // 2),
        max(0, (filled.height() - pixels.height()) // 2),
        min(filled.width(), pixels.width()),
        min(filled.height(), pixels.height()),
    )
    cut.setDevicePixelRatio(ratio)
    return cut


def paint_badge(painter: QPainter, well: QRect, duration: str) -> None:
    """"▶ 0:10" in the picture's bottom right corner."""
    font = ui_font(10, 600)
    text = f"▶ {duration}" if duration else "▶"
    metrics = QFontMetrics(font)
    badge = QRectF(0, 0, metrics.horizontalAdvance(text) + 8, metrics.height() + 1)
    badge.moveBottomRight(QRectF(well).bottomRight())
    badge.translate(-3, -3)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(0, 0, 0, 180))
    painter.drawRoundedRect(badge, 4, 4)
    painter.setFont(font)
    painter.setPen(QColor("#f4f4f5"))
    painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, text)
