"""The bar that says how far along an update is."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from snipux.design import tokens

_HEIGHT = 6
_TICK_MS = 30
_STEP = 0.015
_PIECE = 0.3


class ProgressBar(QWidget):
    """A share of the whole, or a piece going back and forth while there is
    no telling how much there is."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedHeight(_HEIGHT)
        self.fraction: float | None = None
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(_TICK_MS)
        self._timer.timeout.connect(self._step)

    def set_fraction(self, fraction: float | None) -> None:
        self.fraction = fraction
        self._animate()
        self.update()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._animate()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._timer.stop()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        _paint_pill(painter, tokens.Win.CONTROL_BORDER, 0, self.width())
        start, share = self._filled()
        if share > 0:
            # No narrower than it is tall, or the ends stop being round.
            width = max(_HEIGHT, self.width() * share)
            _paint_pill(painter, tokens.Color.ACCENT, self.width() * start, width)
        painter.end()

    def _animate(self) -> None:
        if self.fraction is None and self.isVisible():
            self._timer.start()
        else:
            self._timer.stop()

    def _step(self) -> None:
        self._phase = (self._phase + _STEP) % 2
        self.update()

    def _filled(self) -> tuple[float, float]:
        """Where it starts and how much of the bar it is, both 0 to 1."""
        if self.fraction is not None:
            return 0.0, self.fraction
        there_and_back = 1 - abs(1 - self._phase)
        return there_and_back * (1 - _PIECE), _PIECE


def _paint_pill(painter: QPainter, colour: str, left: float, width: float) -> None:
    painter.setBrush(QColor(colour))
    radius = _HEIGHT / 2
    painter.drawRoundedRect(QRectF(left, 0, width, _HEIGHT), radius, radius)
