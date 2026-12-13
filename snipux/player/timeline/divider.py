"""The line between the picture and the timeline, dragged to give one of
them more room."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter
from PySide6.QtWidgets import QWidget

from ...annotate.colours import rgba
from ...i18n import tr

# Logical pixels. Tall enough to take hold of, and drawn as no more than the
# timeline's top edge and a short grip in the middle of it.
DIVIDER_H = 7
_GRIP_W = 36
_GRIP_H = 3
# What is under it: the timeline's own ground, so it reads as its top edge.
_GROUND = "#111215"


class SplitDivider(QWidget):
    """Says how far it has been dragged; what that means is the split's."""

    pressed = Signal()
    # How far down the pointer is from where it was pressed, in logical
    # pixels; up is less than nothing.
    dragged = Signal(float)
    released = Signal()
    resetRequested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedHeight(DIVIDER_H)
        self.setCursor(Qt.CursorShape.SplitVCursor)
        self.setToolTip(tr("Drag to resize the timeline. Double-click to reset it."))
        self.setAccessibleName(tr("Drag to resize the timeline. Double-click to reset it."))
        self._hovered = False
        # In global coordinates: the divider moves under the pointer as it
        # is dragged, so a position of its own would chase itself.
        self._pressed_at: float | None = None

    @property
    def is_held(self) -> bool:
        return self._pressed_at is not None

    # -- input ---------------------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        self._pressed_at = event.globalPosition().y()
        self.pressed.emit()
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._pressed_at is not None:
            self.dragged.emit(event.globalPosition().y() - self._pressed_at)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._pressed_at is None:
            return
        self._pressed_at = None
        self.released.emit()
        self.update()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.resetRequested.emit()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()

    # -- painting --------------------------------------------------------------

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(_GROUND))
        painter.fillRect(QRectF(0, 0, self.width(), 1), rgba("#ffffff", 0.06))
        grip = QRectF((self.width() - _GRIP_W) / 2, (self.height() - _GRIP_H) / 2 + 0.5,
                      _GRIP_W, _GRIP_H)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(rgba("#ffffff", self._grip_alpha()))
        painter.drawRoundedRect(grip, _GRIP_H / 2, _GRIP_H / 2)
        painter.end()

    def _grip_alpha(self) -> float:
        if self.is_held:
            return 0.42
        return 0.26 if self._hovered else 0.1
