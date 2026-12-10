"""A window's body, its two chrome bands and its outline, as painting."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import QWidget

from ..design import tokens


def paint_frame(
    window: QWidget, *, footer: bool, paint_bands: Callable[[QPainter], None]
) -> None:
    """Painted rather than styled: the 12px radius has to clip the title
    bar and footer fills as well as the body, and a stylesheet on a
    translucent frameless widget leaves square corners behind the
    rounded ones.
    """
    metric, win = tokens.WinMetric, tokens.Win
    painter = QPainter(window)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    rect = QRectF(window.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
    path = QPainterPath()
    path.addRoundedRect(rect, metric.WINDOW_RADIUS, metric.WINDOW_RADIUS)
    painter.setClipPath(path)

    width, footer_top = window.width(), window.height() - metric.FOOTER_H
    chrome = QColor(win.CHROME_BG)
    painter.fillRect(window.rect(), QColor(win.WINDOW_BG))
    painter.fillRect(0, 0, width, metric.TITLEBAR_H, chrome)
    if footer:
        painter.fillRect(0, footer_top, width, metric.FOOTER_H, chrome)

    paint_bands(painter)

    painter.setPen(QColor(win.SEPARATOR))
    painter.drawLine(0, metric.TITLEBAR_H, width, metric.TITLEBAR_H)
    if footer:
        painter.drawLine(0, footer_top, width, footer_top)

    painter.setClipping(False)
    painter.setPen(QColor(win.BORDER))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(rect, metric.WINDOW_RADIUS, metric.WINDOW_RADIUS)
    painter.end()
