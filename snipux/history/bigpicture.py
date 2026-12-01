"""A picture as big as it fits."""

from __future__ import annotations

from PyQt6.QtCore import QRectF, QSizeF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QMouseEvent, QPainter
from PyQt6.QtWidgets import QSizePolicy, QWidget

from ..design import tokens
from ..winchrome import ui_font
from .cardface import paint_play
from .entries import Entry, is_recording, name_of, picture_of, thumbnail_of

_PLAY_R = 40
_NO_PICTURE = QSizeF(640, 360)


class BigPicture(QWidget):
    """At its own size, or smaller if that is what fits. A recording is its
    poster, and a click on it plays it."""

    play_clicked = pyqtSignal()

    def __init__(self, entry: Entry):
        super().__init__()
        self._pressed = False
        self._plays = is_recording(entry)
        self._name = name_of(entry)
        self._image = thumbnail_of(entry) if self._plays else picture_of(entry)
        policy = QSizePolicy.Policy.Expanding
        self.setSizePolicy(policy, policy)
        if self._plays:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def picture_rect(self) -> QRectF:
        """Where the picture is, in this widget's logical pixels."""
        room = QRectF(self.rect())
        size = self._natural_size()
        if self._plays or size.width() > room.width() or size.height() > room.height():
            size = size.scaled(room.size(), Qt.AspectRatioMode.KeepAspectRatio)
        rect = QRectF(room.topLeft(), size)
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
        painter.fillRect(rect, QColor(tokens.Win.WINDOW_BG))
        if self._image is not None:
            painter.drawImage(rect, self._image)
        else:
            painter.setFont(ui_font(13.0, 500))
            painter.setPen(QColor(tokens.Win.TEXT_MUTED))
            below = rect.adjusted(0, rect.height() * 0.6, 0, 0)
            painter.drawText(below, Qt.AlignmentFlag.AlignCenter, self._name)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QColor(tokens.Win.IMAGE_BORDER))
        painter.drawRect(rect)
        if self._plays:
            paint_play(painter, rect.center(), _PLAY_R)
        painter.end()
