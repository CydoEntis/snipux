"""The dashed frame and handles round the selected mark."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QPen

from snipux import markedit, shapes
from snipux.overlay import markzones
from snipux.rail import style

_OUT = 3.0
_HANDLE = 9.0


def paint_mark_frame(painter: QPainter, mark: shapes.Shape) -> None:
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    accent = style.colour("accent")
    pen = QPen(accent, 1.5)
    pen.setDashPattern([4, 3])
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(markedit.bounds(mark).adjusted(-_OUT, -_OUT, _OUT, _OUT), 3, 3)
    painter.setPen(QPen(accent, 1.5))
    painter.setBrush(Qt.GlobalColor.white)
    for point in markzones.handles(mark).values():
        handle = QRectF(0, 0, _HANDLE, _HANDLE)
        handle.moveCenter(point)
        painter.drawRoundedRect(handle, 2, 2)
    painter.restore()
