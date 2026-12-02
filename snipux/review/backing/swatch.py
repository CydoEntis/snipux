"""One thing a picture can be put on, to pick."""

from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QPainter, QPen
from PyQt6.QtWidgets import QAbstractButton

from ...backdrop import GROUNDS, gist, paint_ground, rounded
from ...design import tokens

_SIZE = 32
_RADIUS = 8
_RING = 2
_CHECK = 5                  # of the chequers see-through is shown as


class GroundSwatch(QAbstractButton):
    picked = pyqtSignal(str)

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
        inset = 2 * _RING if self._selected else _RING
        box = rect.adjusted(inset, inset, -inset, -inset)
        painter.save()
        painter.setClipPath(rounded(box, _RADIUS - inset / 2))
        if self._name == "none":
            _paint_chequers(painter, box)
        else:
            paint_ground(painter, box, self._name, _stand_in())
        painter.restore()
        if self._selected:
            painter.setPen(QPen(QColor(tokens.Color.ACCENT), _RING))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            edge = _RING / 2
            painter.drawRoundedRect(rect.adjusted(edge, edge, -edge, -edge), _RADIUS, _RADIUS)
        painter.end()


def _stand_in() -> QImage:
    """For the picture, in the swatch of the ground made of it."""
    image = QImage(2, 2, QImage.Format.Format_RGB32)
    for spot, colour in enumerate(("#d9dde5", "#7f9bc4", "#b48ead", "#e5c07b")):
        image.setPixelColor(spot % 2, spot // 2, QColor(colour))
    return gist(image)


def _paint_chequers(painter: QPainter, box: QRectF) -> None:
    painter.fillRect(box, QColor("#f2f2f2"))
    dark = QColor("#bdbdbd")
    for row in range(int(box.height() // _CHECK) + 1):
        for column in range(row % 2, int(box.width() // _CHECK) + 1, 2):
            painter.fillRect(
                QRectF(box.x() + column * _CHECK, box.y() + row * _CHECK, _CHECK, _CHECK), dark
            )
