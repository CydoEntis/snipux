"""The count before a recording starts."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from snipux.rail import motion, style

DIAMETER = 120
_FILL = QColor(15, 17, 19, 217)
_RING = QColor(255, 255, 255, 26)
_FONT_PX = 56
# Each number arrives large and faint, and settles.
_POP_MS = 350
_POP_SCALE, _POP_OPACITY = 1.25, 0.2


class CountdownNumeral(QWidget):
    """The pre-recording count, centred IN the region.

    Inside rather than on the bar because that is where the user is already
    looking -- they are watching the thing about to be filmed, not the
    chrome.

    A child of the overlay while one is up, and then placed in its
    coordinates. Without a parent it is a window of its own, placed on the
    desktop.
    """

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        if parent is None:
            # `Tool` for the same stacking reason as `RecordingBar`.
            self.setWindowFlags(
                Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
                | Qt.WindowType.Tool
            )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFixedSize(DIAMETER, DIAMETER)
        self._seconds = 0
        # How far the number on show has settled, 0 to 1.
        self._settled = 1.0
        self._pop = QVariantAnimation(self)
        self._pop.setDuration(_POP_MS)
        self._pop.valueChanged.connect(self._settle)

    def set_seconds(self, seconds: int) -> None:
        if seconds != self._seconds:
            motion.run(self._pop, 0.0, 1.0)
        self._seconds = seconds
        self.update()

    def _settle(self, settled: float) -> None:
        self._settled = settled
        self.update()

    def show_centered_on(self, rect) -> None:
        centre = QRectF(rect).center()
        self.move(round(centre.x() - DIAMETER / 2), round(centre.y() - DIAMETER / 2))
        self.show()
        self.raise_()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(_RING, 1))
        painter.setBrush(_FILL)
        painter.drawEllipse(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5))
        painter.setPen(QColor("#ffffff"))
        painter.setFont(style.font(_FONT_PX, 600))
        left = 1.0 - self._settled
        painter.setOpacity(1.0 - left * (1.0 - _POP_OPACITY))
        scale = 1.0 + left * (_POP_SCALE - 1.0)
        centre = QRectF(self.rect()).center()
        painter.translate(centre)
        painter.scale(scale, scale)
        painter.translate(-centre)
        painter.drawText(
            self.rect(), int(Qt.AlignmentFlag.AlignCenter), str(self._seconds)
        )
        painter.end()
