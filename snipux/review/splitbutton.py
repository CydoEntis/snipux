"""The footer's Backdrop button: a split button with a chip of the background."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap

from ..annotate.splitbutton import SplitButton
from .backing.swatch import paint_chip

_CHIP = 12
# Qt puts an icon hard against its words.
_CHIP_GAP = 4


class BackdropButton(SplitButton):
    def show_ground(self, name: str | None) -> None:
        """A chip of the background before the words, or an empty box."""
        self.main.setIcon(QIcon(_chip(name)))
        self.main.setIconSize(QSize(_CHIP + _CHIP_GAP, _CHIP))


def _chip(name: str | None) -> QPixmap:
    ratio = 2
    pixmap = QPixmap((_CHIP + _CHIP_GAP) * ratio, _CHIP * ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    box = QRectF(1, 1, _CHIP * ratio - 2, _CHIP * ratio - 2)
    if name is None:
        painter.setPen(Qt.GlobalColor.gray)
        painter.drawRoundedRect(box, 5, 5)
    else:
        paint_chip(painter, box, name)
    painter.end()
    pixmap.setDevicePixelRatio(ratio)
    return pixmap
