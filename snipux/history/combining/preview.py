"""What they make, as big as it fits."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSizeF, Qt
from PySide6.QtGui import QImage, QMouseEvent, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget


class Preview(QWidget):
    def __init__(self):
        super().__init__()
        self._picture = QImage()
        policy = QSizePolicy.Policy.Expanding
        self.setSizePolicy(policy, policy)

    def show_picture(self, picture: QImage) -> None:
        self._picture = picture
        self.update()

    def picture_rect(self) -> QRectF:
        """In this widget's logical pixels."""
        room = QRectF(self.rect())
        size = QSizeF(self._picture.size()) / self.devicePixelRatioF()
        if size.width() > room.width() or size.height() > room.height():
            size = size.scaled(room.size(), Qt.AspectRatioMode.KeepAspectRatio)
        rect = QRectF(room.topLeft(), size)
        rect.moveCenter(room.center())
        return rect

    def mousePressEvent(self, event: QMouseEvent) -> None:
        # One beside it is left for the overlay, which goes back.
        event.setAccepted(self.picture_rect().contains(event.position()))

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        event.setAccepted(self.picture_rect().contains(event.position()))

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(self.picture_rect(), self._picture)
        painter.end()
