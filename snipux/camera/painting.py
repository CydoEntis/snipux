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
    painter: QPainter, rect: QRectF, image: QImage | None, *,
    mirrored: bool, shape: str = "circle",
) -> None:
    """Paint the bubble into `rect`, widget coordinates. Everything outside
    its outline is left untouched, so on a translucent window it is
    transparent."""
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    inner = rect.adjusted(1, 1, -1, -1)
    painter.save()
    painter.setClipPath(shape_path(inner, shape))
    if image is None or image.isNull():
        _paint_waiting(painter, inner)
    else:
        _paint_picture(painter, inner, image, mirrored)
    painter.restore()
    _paint_ring(painter, inner, shape)


def shape_path(rect: QRectF, shape: str) -> QPainterPath:
    """The outline a bubble of `shape` fills within `rect`."""
    path = QPainterPath()
    if shape == "square":
        path.addRect(rect)
    else:
        path.addEllipse(rect)
    return path


def _paint_picture(painter: QPainter, target: QRectF, image: QImage, mirrored: bool) -> None:
    """The largest piece of the picture with the target's own shape, centred,
    so a 16:9 camera fills a circle or an oval rather than being squeezed."""
    scale = min(image.width() / target.width(), image.height() / target.height())
    width, height = target.width() * scale, target.height() * scale
    source = QRectF(
        (image.width() - width) / 2, (image.height() - height) / 2, width, height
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


def _paint_ring(painter: QPainter, inner: QRectF, shape: str) -> None:
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(_OUTLINE, 1.0))
    painter.drawPath(shape_path(inner, shape))
    half = _RING_WIDTH / 2
    painter.setPen(QPen(_RING, _RING_WIDTH))
    painter.drawPath(shape_path(inner.adjusted(half, half, -half, -half), shape))
