"""A picture as big as it fits."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSizeF, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPainterPath
from PySide6.QtWidgets import QWidget

from ..winchrome import ui_font
from .cardface import paint_duration, paint_play
from .entries import Entry, is_recording, name_of, picture_of, thumbnail_of
from .metrics import CARD_RADIUS, PICTURE_BG, TEXT_MUTED

_PLAY_R = 40
_NO_PICTURE = QSizeF(640, 360)


class BigPicture(QWidget):
    """At its own size, or smaller if that is what fits. A recording is its
    poster, and a click on it plays it."""

    play_clicked = Signal()

    def __init__(self, entry: Entry, duration: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self._pressed = False
        self._duration = duration
        self._plays = is_recording(entry)
        self._name = name_of(entry)
        self._image = thumbnail_of(entry) if self._plays else picture_of(entry)
        if self._plays:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def fitted(self, room: QSizeF) -> QSizeF:
        """The size it is shown at in `room`. A recording fills it, as its
        poster is smaller than it."""
        size = self._natural_size()
        if self._plays or size.width() > room.width() or size.height() > room.height():
            size = size.scaled(room, Qt.AspectRatioMode.KeepAspectRatio)
        return size

    def picture_rect(self) -> QRectF:
        """Where the picture is, in this widget's logical pixels."""
        room = QRectF(self.rect())
        rect = QRectF(room.topLeft(), self.fitted(room.size()))
        rect.moveCenter(room.center())
        return rect

    def _natural_size(self) -> QSizeF:
        if self._image is None:
            return _NO_PICTURE
        # A physical pixel of the snip on a physical pixel of this screen.
        return QSizeF(self._image.size()) / self.devicePixelRatioF()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._pressed = self.picture_rect().contains(event.position())
        # One beside the picture is left for the overlay, which goes back.
        event.setAccepted(self._pressed)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        event.setAccepted(self._pressed)
        if self._pressed and self._plays and self.picture_rect().contains(event.position()):
            self.play_clicked.emit()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        rect = self.picture_rect()
        corners = QPainterPath()
        corners.addRoundedRect(rect, CARD_RADIUS, CARD_RADIUS)
        painter.setClipPath(corners)
        painter.fillRect(rect, QColor(PICTURE_BG))
        if self._image is not None:
            painter.drawImage(rect, self._image)
        else:
            painter.setFont(ui_font(13.0, 500))
            painter.setPen(QColor(TEXT_MUTED))
            below = rect.adjusted(0, rect.height() * 0.6, 0, 0)
            painter.drawText(below, Qt.AlignmentFlag.AlignCenter, self._name)
        if self._plays:
            paint_play(painter, rect.center(), _PLAY_R)
            paint_duration(painter, rect, self._duration)
        painter.end()
