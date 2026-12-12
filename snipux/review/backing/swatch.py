"""One thing a picture can be put on, to pick."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton

from ...backdrop import GROUNDS, gist, paint_ground, rounded
from ...popovers.options.panel import ACCENT

_SIZE = 24
_RADIUS = 7
_RING = 1.5
_CHECK = 6                  # of the chequers see-through is shown as


class GroundSwatch(QAbstractButton):
    picked = Signal(str)

    def __init__(self, name: str):
        super().__init__()
        self._name = name
        self._selected = False
        label, _colours = GROUNDS[name]
        self.setToolTip(label)
        self.setAccessibleName(label)
        self.setFixedSize(_SIZE, _SIZE)
        # The keys are the window's.
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(self._on_clicked)

    @property
    def is_selected(self) -> bool:
        return self._selected

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self.update()

    def _on_clicked(self) -> None:
        self.picked.emit(self._name)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        inset = 2 * _RING if self._selected else 0.5
        paint_chip(painter, rect.adjusted(inset, inset, -inset, -inset), self._name)
        if self._selected:
            painter.setPen(QPen(QColor(ACCENT), _RING))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            edge = _RING / 2
            painter.drawRoundedRect(rect.adjusted(edge, edge, -edge, -edge), _RADIUS, _RADIUS)
        painter.end()


def paint_chip(painter: QPainter, box: QRectF, name: str) -> None:
    """A ground in miniature, over `box`."""
    radius = box.width() / 4
    painter.save()
    painter.setClipPath(rounded(box, radius))
    if name == "none":
        _paint_chequers(painter, box)
    else:
        paint_ground(painter, box, name, _stand_in())
    painter.restore()
    painter.setPen(QPen(QColor(255, 255, 255, 36), 1))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(box, radius, radius)


def _stand_in() -> QImage:
    """For the picture, in the swatch of the ground made of it."""
    image = QImage(2, 2, QImage.Format.Format_RGB32)
    for spot, colour in enumerate(("#d9dde5", "#7f9bc4", "#b48ead", "#e5c07b")):
        image.setPixelColor(spot % 2, spot // 2, QColor(colour))
    return gist(image)


def _paint_chequers(painter: QPainter, box: QRectF) -> None:
    painter.fillRect(box, QColor("#1d1e22"))
    light = QColor("#3a3c42")
    for row in range(int(box.height() // _CHECK) + 1):
        for column in range(row % 2, int(box.width() // _CHECK) + 1, 2):
            painter.fillRect(
                QRectF(box.x() + column * _CHECK, box.y() + row * _CHECK, _CHECK, _CHECK), light
            )
