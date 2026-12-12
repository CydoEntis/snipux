"""The shelf of effects, floating over the bottom of the picture."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QWidget

from ... import design
from ...i18n import tr
from ...pro import is_locked
from ...pro.badges import paint_badge
from ...winchrome import ui_font
from ..transport.button import BarButton
from .kinds import KINDS, PRO_KINDS, Kind

_CARD_W = 150
_CARD_H = 44
_PAD = 6
_GAP = 6
_CLOSE = 28


class _Card(QWidget):
    """Clicked, it is added at the playhead; dragged, where it is dropped."""

    picked = Signal(str)
    dragged = Signal(str, QPoint)
    dropped = Signal(str, QPoint)

    def __init__(self, kind: Kind, parent: QWidget):
        super().__init__(parent)
        self.kind = kind
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setToolTip(tr("Drag onto the Effects row, or click to add at the playhead"))
        self.setFixedHeight(_CARD_H)
        self.setMinimumWidth(92)
        self.setMaximumWidth(_CARD_W)
        self._pressed: QPoint | None = None
        self._dragging = False
        self._hover = False

    def sizeHint(self) -> QSize:
        return QSize(_CARD_W, _CARD_H)

    def enterEvent(self, event) -> None:
        self._hover = True
        self.update()

    def leaveEvent(self, event) -> None:
        self._hover = False
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = event.globalPosition().toPoint()
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._pressed is None:
            return
        here = event.globalPosition().toPoint()
        self._dragging = self._dragging or (here - self._pressed).manhattanLength() > 6
        if self._dragging:
            self.dragged.emit(self.kind.id, here)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        pressed, dragging = self._pressed, self._dragging
        self._pressed, self._dragging = None, False
        if pressed is None:
            return
        if dragging:
            self.dropped.emit(self.kind.id, event.globalPosition().toPoint())
        elif self.rect().contains(event.position().toPoint()):
            self.picked.emit(self.kind.id)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 22 if self._hover else 11))
        painter.drawRoundedRect(QRectF(self.rect()), 8, 8)
        chip = QColor(self.kind.colour)
        chip.setAlphaF(0.20)
        painter.setBrush(chip)
        painter.drawRoundedRect(QRectF(9, 9, 26, 26), 7, 7)
        icon = design.icon(self.kind.icon, QColor(self.kind.colour)).pixmap(QSize(14, 14))
        painter.drawPixmap(15, 15, icon)
        self._paint_words(painter)
        if is_locked(PRO_KINDS.get(self.kind.id, "")):
            paint_badge(painter, self.width() - 5, 4)
        painter.end()

    def _paint_words(self, painter: QPainter) -> None:
        for text, top, size, weight, colour in (
            (self.kind.name, 7, 12, 500, "#f4f4f5"),
            (self.kind.hint, 23, 11, 400, "#8b9099"),
        ):
            painter.setFont(ui_font(size, weight))
            painter.setPen(QColor(colour))
            rect = QRectF(44, top, self.width() - 50, 15)
            elided = painter.fontMetrics().elidedText(
                text, Qt.TextElideMode.ElideRight, int(rect.width())
            )
            painter.drawText(rect, int(Qt.AlignmentFlag.AlignVCenter), elided)


class EffectsShelf(QWidget):
    picked = Signal(str)
    dragged = Signal(str, QPoint)
    dropped = Signal(str, QPoint)
    closed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(_PAD, _PAD, _PAD, _PAD)
        row.setSpacing(_GAP)
        self.cards: dict[str, _Card] = {}
        for kind in KINDS:
            card = _Card(kind, self)
            card.picked.connect(self.picked)
            card.dragged.connect(self.dragged)
            card.dropped.connect(self.dropped)
            self.cards[kind.id] = card
            row.addWidget(card)
        self.close_button = BarButton("close", tone="bare", parent=self)
        self.close_button.setToolTip(tr("Close the effects"))
        self.close_button.clicked.connect(self.closed)
        row.addWidget(self.close_button)
        self.hide()

    def width_in(self, room: int) -> int:
        """As wide as its cards, or as `room` allows."""
        whole = len(KINDS) * (_CARD_W + _GAP) + _CLOSE + 2 * _PAD
        return min(whole, room)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(255, 255, 255, 22), 1))
        painter.setBrush(QColor("#1b1c20"))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 11, 11)
        painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        # Not through to the picture under it.
        event.accept()
