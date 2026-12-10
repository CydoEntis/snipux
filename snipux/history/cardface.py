"""The picture on a card: the capture, scaled to cover; or its words."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPixmap, QPolygonF

from ..design import tokens
from ..winchrome import mono_font, ui_font
from .entries import Entry, name_of, text_of
from .metrics import PICTURE_BG, TEXT_MUTED, TEXT_SOFT, THUMB_RADIUS
from .paint import faded, rounded

_WRAPPED = (
    int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
    | int(Qt.TextFlag.TextWrapAnywhere)
)
_INSET = 12
_PLAY_R = 22


class CardFace:
    """Keeps the scaled copy of one picture, as large as it was last painted."""

    def __init__(self, entry: Entry):
        self._entry = entry
        self._pixmap: QPixmap | None = None
        self._of: tuple | None = None

    def paint(self, painter: QPainter, rect: QRectF, image: QImage | None) -> None:
        painter.save()
        clip = QPainterPath()
        clip.addRoundedRect(rect, THUMB_RADIUS, THUMB_RADIUS)
        painter.setClipPath(clip, Qt.ClipOperation.IntersectClip)
        painter.fillRect(rect, QColor(PICTURE_BG))
        words = text_of(self._entry)
        if words is not None:
            self._paint_words(painter, rect, words)
        elif image is not None:
            self._paint_picture(painter, rect, image)
        else:
            self._paint_name(painter, rect)
        painter.restore()

    def _paint_picture(self, painter: QPainter, rect: QRectF, image: QImage) -> None:
        ratio = painter.device().devicePixelRatioF()
        wanted = (image.cacheKey(), round(rect.width()), round(rect.height()), ratio)
        if self._of != wanted:
            self._pixmap, self._of = _covering(image, rect.size(), ratio), wanted
        shown = self._pixmap.deviceIndependentSize()
        painter.drawPixmap(rect.center() - QPointF(shown.width(), shown.height()) / 2, self._pixmap)

    def _paint_words(self, painter: QPainter, rect: QRectF, words: str) -> None:
        painter.setFont(ui_font(13.0, 400))
        painter.setPen(QColor(TEXT_SOFT))
        painter.drawText(rect.adjusted(_INSET, _INSET, -_INSET, -_INSET), _WRAPPED, words[:1000])

    def _paint_name(self, painter: QPainter, rect: QRectF) -> None:
        painter.setFont(ui_font(12.5, 500))
        painter.setPen(QColor(TEXT_MUTED))
        room = rect.adjusted(_INSET, _INSET, -_INSET, -_INSET)
        name = painter.fontMetrics().elidedText(
            name_of(self._entry), Qt.TextElideMode.ElideMiddle, int(room.width())
        )
        painter.drawText(room, Qt.AlignmentFlag.AlignCenter, name)


def _covering(image: QImage, size: QSizeF, ratio: float) -> QPixmap:
    """`image` filling all of `size`, logical, cut off where its shape differs."""
    box = (size * ratio).toSize()
    filled = image.scaled(
        box, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    filled = filled.copy(
        (filled.width() - box.width()) // 2, (filled.height() - box.height()) // 2,
        box.width(), box.height(),
    )
    pixmap = QPixmap.fromImage(filled)
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


def paint_duration(painter: QPainter, thumb: QRectF, duration: str) -> None:
    """Bottom left of a recording's picture: that it plays, and how long."""
    painter.setFont(mono_font(11.0, 500))
    wide = painter.fontMetrics().horizontalAdvance(duration) if duration else -4
    badge = QRectF(thumb.left() + 8, thumb.bottom() - 28, wide + 25, 20)
    rounded(painter, badge, 5, faded("#000000", 0.7))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#ffffff"))
    at = QPointF(badge.left() + 7, badge.center().y())
    painter.drawPolygon(QPolygonF([at + QPointF(0, -4.5), at + QPointF(7, 0), at + QPointF(0, 4.5)]))
    painter.setPen(QColor("#ffffff"))
    painter.drawText(badge.adjusted(18, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, duration)


def paint_play(painter: QPainter, at: QPointF, radius: float = _PLAY_R) -> None:
    """What says that this one moves."""
    rounded(
        painter, QRectF(at.x() - radius, at.y() - radius, 2 * radius, 2 * radius),
        radius, faded("#000000", 0.7),
    )
    painter.setBrush(QColor(tokens.Win.ICON_ACTIVE))
    painter.drawPolygon(QPolygonF([
        at + QPointF(-0.28, -0.4) * radius,
        at + QPointF(0.46, 0) * radius,
        at + QPointF(-0.28, 0.4) * radius,
    ]))
