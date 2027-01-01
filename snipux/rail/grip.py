"""The dots at the start of a rail that say it can be dragged."""

from __future__ import annotations

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QWidget

from . import style

_WIDTH = 18
_DOT = 1.5          # radius
_STEP = 5           # between the centres of two dots
_ROWS = 3


class Grip(QWidget):
    """Only a mark: it declines its presses, so the rail it is on gets them
    and is dragged by them."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setFixedSize(_WIDTH, style.Metric.BUTTON)

    def enterEvent(self, event) -> None:
        self.update()

    def leaveEvent(self, event) -> None:
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(style.colour("icon_hover" if self.underMouse() else "icon"))
        centre = QPointF(self.width() / 2, self.height() / 2)
        for row in range(_ROWS):
            down = (row - (_ROWS - 1) / 2) * _STEP
            for across in (-_STEP / 2, _STEP / 2):
                painter.drawEllipse(centre + QPointF(across, down), _DOT, _DOT)
        painter.end()
