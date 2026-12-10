"""Where a step was clicked, shown on its picture."""

from __future__ import annotations

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen

# Of the picture's middling side, and within these.
_SHARE, _LEAST, _MOST = 0.022, 14, 34
_RING = "#ff3b30"


def mark_spot(picture: QImage, spot: QPointF) -> QImage:
    marked = picture.convertToFormat(QImage.Format.Format_RGB32)
    marked.setDevicePixelRatio(1)
    side = (marked.width() * marked.height()) ** 0.5
    radius = max(_LEAST, min(side * _SHARE, _MOST))
    painter = QPainter(marked)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    wash = QColor(_RING)
    wash.setAlphaF(0.18)
    painter.setBrush(wash)
    # White outside it, so that it is seen on red too.
    painter.setPen(QPen(QColor(255, 255, 255, 220), radius * 0.3))
    painter.drawEllipse(spot, radius, radius)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(_RING), radius * 0.18))
    painter.drawEllipse(spot, radius, radius)
    painter.end()
    return marked
