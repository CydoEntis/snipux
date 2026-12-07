"""What the bubble looks like: the camera's picture cut to a circle, with a
ring round it so it reads against any background."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen

from snipux import design

# White, so the bubble is told apart from a dark window behind it, with a
# hairline of dark outside that for a light one.
_RING = QColor(255, 255, 255, 230)
_RING_WIDTH = 3.0
_OUTLINE = QColor(0, 0, 0, 90)
# Behind the camera's glyph until the first picture arrives.
_WAITING_FILL = QColor("#1d2026")
_WAITING_GLYPH = QColor("#9aa1ad")


def paint_bubble(
    painter: QPainter, rect: QRectF, image: QImage | None, *, mirrored: bool
) -> None:
    """Paint the bubble into `rect`, widget coordinates. Everything outside
    the circle is left untouched, so on a translucent window it is
    transparent."""
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    inner = rect.adjusted(1, 1, -1, -1)
    circle = QPainterPath()
    circle.addEllipse(inner)
    painter.save()
    painter.setClipPath(circle)
    if image is None or image.isNull():
        _paint_waiting(painter, inner)
    else:
        _paint_picture(painter, inner, image, mirrored)
    painter.restore()
    _paint_ring(painter, inner)


def _paint_picture(painter: QPainter, target: QRectF, image: QImage, mirrored: bool) -> None:
    """The middle square of the picture, so a 16:9 camera fills the circle
    rather than being squeezed into it."""
    side = min(image.width(), image.height())
    source = QRectF(
        (image.width() - side) / 2, (image.height() - side) / 2, side, side
    )
    if mirrored:
        painter.translate(target.center().x() * 2, 0)
        painter.scale(-1, 1)
    painter.drawImage(target, image, source)


def _paint_waiting(painter: QPainter, target: QRectF) -> None:
    painter.fillRect(target, _WAITING_FILL)
    glyph = round(target.width() / 4)
    design.icon("camcorder", _WAITING_GLYPH).paint(
        painter,
        round(target.center().x() - glyph / 2),
        round(target.center().y() - glyph / 2),
        glyph,
        glyph,
    )


def _paint_ring(painter: QPainter, inner: QRectF) -> None:
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(_OUTLINE, 1.0))
    painter.drawEllipse(inner)
    half = _RING_WIDTH / 2
    painter.setPen(QPen(_RING, _RING_WIDTH))
    painter.drawEllipse(inner.adjusted(half, half, -half, -half))
