"""What a picture can be put on."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter

from ..i18n import tr

# Name -> what it is called, and its colours from corner to corner. These are
# drawn on pictures: no theme changes them.
GROUNDS: dict[str, tuple[str, tuple[str, ...]]] = {
    "dusk": (tr("Dusk"), ("#ff8a5c", "#d6478f", "#5b3fd6")),
    "ocean": (tr("Ocean"), ("#36d1dc", "#3a7bd5", "#2b4fb8")),
    "meadow": (tr("Meadow"), ("#c6ea6d", "#4fbf73", "#168a72")),
    "berry": (tr("Berry"), ("#f857a6", "#b23cd8", "#5a2bd0")),
    "peach": (tr("Peach"), ("#ffe0c2", "#ffb3a7", "#ff8fb1")),
    "sky": (tr("Sky"), ("#e0f2ff", "#b6d8ff", "#9db8ff")),
    "night": (tr("Night"), ("#3a4056", "#1d2132", "#0f111b")),
    "white": (tr("White"), ("#ffffff",)),
    "black": (tr("Black"), ("#101114",)),
    "picture": (tr("The picture, blurred"), ()),
    "none": (tr("See-through"), ()),
}

# How few pixels the picture is taken down to, to be blurred on the way back up.
_BLUR = QSize(12, 12)
_ANY_SHAPE = Qt.AspectRatioMode.IgnoreAspectRatio
_SMOOTH = Qt.TransformationMode.SmoothTransformation
_BLUR_SHADE = 60            # of black, out of 255: what is on it stands out


def gist(picture: QImage) -> QImage:
    """All that the ground made of a picture needs of it."""
    return picture.scaled(_BLUR, _ANY_SHAPE, _SMOOTH)


def paint_ground(painter: QPainter, rect: QRectF, name: str, gist: QImage) -> None:
    """Over all of `rect`."""
    if name == "picture":
        _paint_blurred(painter, rect, gist)
    elif name != "none":
        _paint_colours(painter, rect, GROUNDS[name][1])


def _paint_colours(painter: QPainter, rect: QRectF, colours: tuple[str, ...]) -> None:
    if len(colours) == 1:
        painter.fillRect(rect, QColor(colours[0]))
        return
    gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
    for place, colour in enumerate(colours):
        gradient.setColorAt(place / (len(colours) - 1), QColor(colour))
    painter.fillRect(rect, gradient)


def _paint_blurred(painter: QPainter, rect: QRectF, gist: QImage) -> None:
    # Up in two steps: straight up from so few, each pixel shows.
    blurred = gist.scaled(gist.size() * 8, _ANY_SHAPE, _SMOOTH)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.fillRect(rect, Qt.GlobalColor.black)
    painter.drawImage(rect, blurred)
    painter.fillRect(rect, QColor(0, 0, 0, _BLUR_SHADE))
    painter.restore()
