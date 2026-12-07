"""The surface of something that hangs from a monitor's top edge."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath

from .surface import _Surface


def docked_path(rect: QRectF, radii, *, closed: bool) -> QPainterPath:
    """The outline of a surface hanging from the top edge of a monitor.

    `radii` is (top-left, top-right, bottom-right, bottom-left). Closed, the
    path is the fill. Open, it is the border, which has no top edge: the row
    hangs from the monitor's edge rather than floating near it, and a line
    along that edge would draw exactly the gap the design closes.
    """
    top_left, top_right, bottom_right, bottom_left = radii
    left, top, right, bottom = rect.left(), rect.top(), rect.right(), rect.bottom()
    path = QPainterPath()
    if closed:
        path.moveTo(left + top_left, top)
        path.lineTo(right - top_right, top)
        if top_right:
            path.arcTo(QRectF(right - 2 * top_right, top, 2 * top_right, 2 * top_right), 90, -90)
    else:
        path.moveTo(right, top + top_right)
    path.lineTo(right, bottom - bottom_right)
    if bottom_right:
        path.arcTo(
            QRectF(right - 2 * bottom_right, bottom - 2 * bottom_right,
                   2 * bottom_right, 2 * bottom_right),
            0, -90,
        )
    path.lineTo(left + bottom_left, bottom)
    if bottom_left:
        path.arcTo(
            QRectF(left, bottom - 2 * bottom_left, 2 * bottom_left, 2 * bottom_left), 270, -90
        )
    path.lineTo(left, top + top_left)
    if closed:
        if top_left:
            path.arcTo(QRectF(left, top, 2 * top_left, 2 * top_left), 180, -90)
        path.closeSubpath()
    return path


def paint_docked(
    painter: QPainter, widget: _Surface, radii, fill: QColor, border: QColor
) -> None:
    """Fill and border a docked surface, on its glass: the frame behind it
    blurred, under the fill (`snipux.glass`).

    Alpha, never opacity: the fill is translucent and everything painted on
    it afterwards is fully opaque. `windowOpacity` would wash the icons out
    with the ground.
    """
    rect = QRectF(widget.rect())
    widget.glass.paint(painter, docked_path(rect, radii, closed=True), fill)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(border)
    # Half a pixel in, so the 1px border lands on whole logical pixels.
    painter.drawPath(docked_path(rect.adjusted(0.5, 0, -0.5, -0.5), radii, closed=False))
