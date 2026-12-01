"""What a card shows: its picture, its words, or its name."""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, QSize, QSizeF, Qt
from PyQt6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap, QPolygonF

from .. import design
from ..design import tokens
from ..winchrome import ui_font
from .entries import Entry, is_recording, name_of, text_of, thumbnail_of
from .metrics import CARD_MIN_W, CARD_PAD, PICTURE_MAX_RATIO

_WORDS = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
_PLAY_R = 22


class CardFace:
    """The inside of one card, at most `picture_h` logical pixels tall."""

    def __init__(self, entry: Entry, picture_h: int):
        self._entry = entry
        self._image = thumbnail_of(entry)
        self._pixmap: QPixmap | None = None
        self.size = self._size(picture_h)

    def _size(self, picture_h: int) -> QSize:
        most = QSizeF(picture_h * PICTURE_MAX_RATIO, picture_h)
        if self._image is None:
            return QSizeF(picture_h * 1.2, picture_h * 0.75).toSize()
        shown = QSizeF(self._image.size())
        if shown.width() > most.width() or shown.height() > most.height():
            shown = shown.scaled(most, Qt.AspectRatioMode.KeepAspectRatio)
        return QSize(max(CARD_MIN_W, round(shown.width())), max(48, round(shown.height())))

    def paint(self, painter: QPainter, rect: QRectF) -> None:
        painter.fillRect(rect, QColor(tokens.Win.WINDOW_BG))
        words = text_of(self._entry)
        if self._image is not None:
            self._paint_picture(painter, rect)
        elif words is not None:
            self._paint_words(painter, rect, words)
        else:
            self._paint_name(painter, rect)
        if is_recording(self._entry):
            paint_play(painter, rect.center())

    def _paint_picture(self, painter: QPainter, rect: QRectF) -> None:
        if self._pixmap is None:
            # Here rather than when the card is built: a card off the end of
            # the line is never painted, and scaling a 4K copy takes a while.
            self._pixmap = _fitted(self._image, rect.size(), painter.device().devicePixelRatioF())
        shown = self._pixmap.deviceIndependentSize()
        painter.drawPixmap(rect.center() - QPointF(shown.width(), shown.height()) / 2, self._pixmap)

    def _paint_words(self, painter: QPainter, rect: QRectF, words: str) -> None:
        painter.setFont(ui_font(13.0, 400))
        painter.setPen(QColor(tokens.Win.TEXT_BODY))
        painter.drawText(
            rect.adjusted(CARD_PAD, CARD_PAD, -CARD_PAD, -CARD_PAD),
            int(_WORDS) | int(Qt.TextFlag.TextWrapAnywhere), words,
        )

    def _paint_name(self, painter: QPainter, rect: QRectF) -> None:
        painter.setFont(ui_font(12.5, 500))
        painter.setPen(QColor(tokens.Win.TEXT_MUTED))
        room = rect.adjusted(CARD_PAD, CARD_PAD, -CARD_PAD, -CARD_PAD)
        name = painter.fontMetrics().elidedText(
            name_of(self._entry), Qt.TextElideMode.ElideMiddle, int(room.width())
        )
        painter.drawText(room, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, name)


def _fitted(image: QImage, size: QSizeF, ratio: float) -> QPixmap:
    """`image` inside `size`, logical, sharp at `ratio`; never blown up."""
    box = (size * ratio).toSize()
    if image.width() > box.width() or image.height() > box.height():
        image = image.scaled(
            box, Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    pixmap = QPixmap.fromImage(image)
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


def paint_play(painter: QPainter, at: QPointF, radius: float = _PLAY_R) -> None:
    """What says that this one moves."""
    painter.setPen(Qt.PenStyle.NoPen)
    ground = QColor(tokens.Surface.SCRIM)
    ground.setAlphaF(0.72)
    painter.setBrush(ground)
    painter.drawEllipse(at, radius, radius)
    painter.setBrush(QColor(tokens.Win.ICON_ACTIVE))
    painter.drawPolygon(QPolygonF([
        at + QPointF(-0.28, -0.4) * radius,
        at + QPointF(0.46, 0) * radius,
        at + QPointF(-0.28, 0.4) * radius,
    ]))


def glyph(name: str) -> QIcon:
    return design.icon(name, tokens.Win.TEXT_SECONDARY)
