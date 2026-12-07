"""Putting a picture on its backdrop. Every length here is in the picture's
own pixels, or in those times whatever `scale` is."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, QSizeF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath

from .grounds import gist, paint_ground
from .style import LIMIT, Backdrop

# Of the picture's middling side: the room around it and how round it is, at
# the most, and how far its shadow reaches.
_MOST_PADDING = 0.22
_MOST_ROUNDING = 0.07
_SHADOW_REACH = 0.035
_SHADOW_STEPS = 18
_SHADOW_ALPHA = 0.34


def _side(size: QSize) -> float:
    """A wide strip is neither lost in as much room as its length would ask
    for, nor left with as little as its height would."""
    return (size.width() * size.height()) ** 0.5


def margin(size: QSize, backdrop: Backdrop) -> int:
    """How much room there is on each side of a picture of `size`."""
    return round(_side(size) * _MOST_PADDING * backdrop.padding / LIMIT)


def corner(size: QSize, backdrop: Backdrop) -> float:
    most = min(size.width(), size.height()) / 2
    return min(most, _side(size) * _MOST_ROUNDING * backdrop.rounding / LIMIT)


def rounded(rect: QRectF, radius: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    return path


def paint_around(
    painter: QPainter, at: QRectF, size: QSize, backdrop: Backdrop, gist: QImage
) -> None:
    """What is behind a picture of `size` that is shown at `at`."""
    scale = at.width() / size.width()
    room = margin(size, backdrop) * scale
    paint_ground(painter, at.adjusted(-room, -room, room, room), backdrop.ground, gist)
    if backdrop.shadow and room:
        _paint_shadow(
            painter, at, corner(size, backdrop) * scale,
            min(room, _side(size) * _SHADOW_REACH * scale),
        )


def _paint_shadow(painter: QPainter, at: QRectF, radius: float, reach: float) -> None:
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    shade = QColor(Qt.GlobalColor.black)
    shade.setAlphaF(_SHADOW_ALPHA / _SHADOW_STEPS)
    painter.setBrush(shade)
    # A little below it: light comes from above.
    base = at.translated(0, reach * 0.3)
    for step in range(_SHADOW_STEPS):
        out = reach * (2 * (step + 1) / _SHADOW_STEPS - 1) * 0.7
        if base.width() + 2 * out > 0 and base.height() + 2 * out > 0:
            painter.drawRoundedRect(
                base.adjusted(-out, -out, out, out), max(0, radius + out), max(0, radius + out)
            )
    painter.restore()


def put_on(picture: QImage, backdrop: Backdrop) -> QImage:
    size = picture.size()
    room = margin(size, backdrop)
    image = QImage(
        size + QSize(2 * room, 2 * room), QImage.Format.Format_ARGB32_Premultiplied
    )
    image.fill(Qt.GlobalColor.transparent)
    at = QRectF(QRect(room, room, size.width(), size.height()))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    paint_around(painter, at, size, backdrop, gist(picture))
    painter.setClipPath(rounded(at, corner(size, backdrop)))
    # Its own pixels, whatever it says about the screen it came from.
    painter.drawImage(at, picture, QRectF(QPointF(0, 0), QSizeF(size)))
    painter.end()
    return image
