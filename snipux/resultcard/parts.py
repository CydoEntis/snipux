"""The card's thumbnail: click it to edit, drag it into another program."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractButton, QApplication, QWidget

from snipux.i18n import tr
from snipux.rail import motion, style

from . import look

_GROWN = 0.03
_HOVER_MS = 150
_BADGE_INSET = 5
_BADGE_H = 15
_PLAY = 6


class Thumbnail(QAbstractButton):
    """The picture, filling its box; a recording's has a badge saying how
    long it ran."""

    # The pointer has been pulled away with the button down.
    dragged = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedSize(
            look.THUMB_W + 2 * look.THUMB_ROOM, look.THUMB_H + 2 * look.THUMB_ROOM
        )
        self.setAccessibleName(tr("Open in Edit"))
        self.picture: QImage | None = None
        self.duration: str | None = None
        self.draggable = False
        self._pressed_at: QPoint | None = None
        self._grown = 0.0
        self._growing = QVariantAnimation(self)
        self._growing.setDuration(_HOVER_MS)
        self._growing.valueChanged.connect(self._grow)

    def show_picture(
        self, picture: QImage | None, duration: str | None, *, opens: bool, drags: bool
    ) -> None:
        self.picture, self.duration, self.draggable = picture, duration, drags
        self.setCursor(
            Qt.CursorShape.OpenHandCursor if drags
            else Qt.CursorShape.PointingHandCursor if opens
            else Qt.CursorShape.ArrowCursor
        )
        self.setToolTip(tr("Click to edit · drag into any app") if opens and drags else "")
        self.update()

    def set_picture(self, picture: QImage) -> None:
        self.picture = picture
        self.update()

    def _grow(self, value: float) -> None:
        self._grown = value
        self.update()

    def enterEvent(self, event) -> None:
        motion.run(self._growing, self._grown, 1.0)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        motion.run(self._growing, self._grown, 0.0)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed_at = event.position().toPoint()
        super().mousePressEvent(event)
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        start = self._pressed_at
        if start is None or not self.draggable:
            return
        moved = (event.position().toPoint() - start).manhattanLength()
        if moved >= QApplication.startDragDistance():
            self._pressed_at = None
            # Let go of, so that the drag's end is not taken for a click.
            self.setDown(False)
            self.dragged.emit()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        middle = QRectF(self.rect()).center()
        scale = 1.0 + _GROWN * self._grown
        painter.translate(middle)
        painter.scale(scale, scale)
        painter.translate(-middle)
        box = QRectF(self.rect()).adjusted(
            look.THUMB_ROOM, look.THUMB_ROOM, -look.THUMB_ROOM, -look.THUMB_ROOM
        )
        self._paint_picture(painter, box)
        if self.duration is not None:
            self._paint_badge(painter, box)
        painter.end()

    def _paint_picture(self, painter: QPainter, box: QRectF) -> None:
        clip = QPainterPath()
        clip.addRoundedRect(box, look.THUMB_RADIUS, look.THUMB_RADIUS)
        painter.save()
        painter.setClipPath(clip)
        painter.fillRect(box, style.colour("track"))
        if self.picture is not None and not self.picture.isNull():
            painter.drawImage(box, self.picture, _middle_of(self.picture, box))
        painter.restore()
        painter.setPen(QPen(look.colour("thumb_ring"), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(
            box.adjusted(-0.5, -0.5, 0.5, 0.5), look.THUMB_RADIUS, look.THUMB_RADIUS
        )

    def _paint_badge(self, painter: QPainter, box: QRectF) -> None:
        font = style.font(10, 500, mono=True)
        words = QFontMetricsF(font).horizontalAdvance(self.duration)
        width = 5 + _PLAY + (3 + words if self.duration else 0) + 5
        badge = QRectF(
            box.left() + _BADGE_INSET, box.bottom() - _BADGE_INSET - _BADGE_H,
            width, _BADGE_H,
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(look.colour("badge"))
        painter.drawRoundedRect(badge, 4, 4)
        left, middle = badge.left() + 5, badge.center().y()
        triangle = QPainterPath(QPointF(left, middle - 3.5))
        triangle.lineTo(left + _PLAY, middle)
        triangle.lineTo(left, middle + 3.5)
        triangle.closeSubpath()
        painter.fillPath(triangle, QColor("white"))
        painter.setFont(font)
        painter.setPen(QColor("white"))
        painter.drawText(
            QRectF(left + _PLAY + 3, badge.top(), words + 1, badge.height()),
            Qt.AlignmentFlag.AlignVCenter, self.duration,
        )


def _middle_of(picture: QImage, box: QRectF) -> QRectF:
    """The part of `picture`, in its own pixels, shaped like `box`."""
    wanted = box.width() / box.height()
    width, height = float(picture.width()), float(picture.height())
    if width / height > wanted:
        width = height * wanted
    else:
        height = width / wanted
    return QRectF(
        (picture.width() - width) / 2, (picture.height() - height) / 2, width, height
    )
