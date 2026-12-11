"""Float on screen: a picture from Recents kept on top of everything."""

from __future__ import annotations

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QCursor, QGuiApplication, QImage

from snipux import history
from snipux.app.pins import Pins
from snipux.history import Entry

# How much of the screen one may take, of what was not cut from it just now.
_SHARE = 0.6


def float_on_screen(entry: Entry, pins: Pins) -> None:
    image = history.picture_of(entry)
    if image is not None:
        pins.show(image, _rect_for(image))


def _rect_for(image: QImage) -> QRect:
    """In the middle of the screen in use, at its own size if that leaves
    room. Logical, virtual-desktop coordinates."""
    screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
    area = screen.availableGeometry()
    size = (image.size().toSizeF() / screen.devicePixelRatio()).toSize()
    most: QSize = area.size() * _SHARE
    if size.width() > most.width() or size.height() > most.height():
        size = size.scaled(most, Qt.AspectRatioMode.KeepAspectRatio)
    rect = QRect(area.topLeft(), size)
    rect.moveCenter(area.center())
    return rect
