"""The card's thumbnail and its one-word title."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QImage, QPainter, QPainterPath
from PySide6.QtWidgets import QAbstractButton, QWidget

from snipux.i18n import tr
from snipux.rail import icons, style

_THUMB = QSize(64, 40)
_THUMB_RADIUS = 6
_PLAY = 8
_CHECK = 14
_GAP = 6
_PAD_RIGHT = 4


class Thumbnail(QAbstractButton):
    """The picture, filling its box; a recording's has a play mark and how
    long it ran over it."""

    def __init__(
        self, picture: QImage | None, duration: str | None, parent: QWidget | None = None
    ):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(_THUMB)
        self.setAccessibleName(tr("Open"))
        self.picture = picture
        self.duration = duration

    def set_picture(self, picture: QImage) -> None:
        self.picture = picture
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        box = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(box, _THUMB_RADIUS, _THUMB_RADIUS)
        painter.setClipPath(clip)
        painter.fillRect(box, style.colour("track"))
        if self.picture is not None and not self.picture.isNull():
            painter.drawImage(box, self.picture, _middle_of(self.picture, box))
        if self.duration is not None:
            self._paint_video_mark(painter, box)
        painter.end()

    def _paint_video_mark(self, painter: QPainter, box: QRectF) -> None:
        veil = style.colour("track")
        veil.setAlphaF(0.5)
        painter.fillRect(box, veil)
        font = style.font(11, mono=True)
        words = QFontMetricsF(font).horizontalAdvance(self.duration)
        total = _PLAY + (4 + words if self.duration else 0)
        left, middle = box.center().x() - total / 2, box.center().y()
        triangle = QPainterPath(QPointF(left, middle - 5))
        triangle.lineTo(left + _PLAY, middle)
        triangle.lineTo(left, middle + 5)
        triangle.closeSubpath()
        painter.fillPath(triangle, QColor("white"))
        painter.setFont(font)
        painter.setPen(QColor("white"))
        painter.drawText(
            QRectF(left + _PLAY + 4, box.top(), words + 1, box.height()),
            Qt.AlignmentFlag.AlignVCenter, self.duration,
        )


class Title(QWidget):
    """An accent check and what happened."""

    def __init__(self, text: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.set_text(text)

    def set_text(self, text: str) -> None:
        self.text = text
        wide = QFontMetricsF(style.font(13, 600)).horizontalAdvance(text)
        self.setFixedSize(round(_CHECK + _GAP + wide) + 1 + _PAD_RIGHT, _THUMB.height())
        self.setAccessibleName(text)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        check = QRectF(0, (self.height() - _CHECK) / 2, _CHECK, _CHECK)
        icons.paint(painter, "check", style.colour("accent"), check, weight=2.8)
        painter.setFont(style.font(13, 600))
        painter.setPen(style.colour("text"))
        painter.drawText(
            self.rect().adjusted(_CHECK + _GAP, 0, 0, 0),
            Qt.AlignmentFlag.AlignVCenter, self.text,
        )
        painter.end()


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
