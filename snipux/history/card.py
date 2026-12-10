"""One of the recents, however it is shown: the card all three views are made
of."""

from __future__ import annotations

from typing import NamedTuple

from PySide6.QtCore import QMargins, QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QTransform
from PySide6.QtWidgets import QApplication, QWidget

from ..design import tokens
from ..winchrome import ui_font
from .actions import actions_for
from .cardface import CardFace, paint_duration
from .cardfooter import paint_footer
from .catalog import Catalog
from .describing import RECORDING, how_long_ago, kind_name, kind_of
from .entries import Entry, taken_at, text_of
from .loading import Thumbnails
from .metrics import (
    CARD_PAD, CARD_RADIUS, FOOTER_H, MULTI, PANEL, PICK_MARK, PILL_IN, THUMB_RATIO,
)
from .paint import faded, ring, rounded, shadow
from .pill import Pill


class Context(NamedTuple):
    """What every card is made with."""

    catalog: Catalog
    thumbnails: Thumbnails
    can_float: bool


def card_height(width: int) -> int:
    return CARD_PAD + round((width - 2 * CARD_PAD) / THUMB_RATIO) + FOOTER_H


class Card(QWidget):
    """A click selects it, two open the preview, a pull drags it out. `margins`
    is the room round the card itself inside this widget, for its shadow."""

    clicked = Signal()
    opened = Signal()
    acted = Signal(object)      # an Action
    dragged = Signal()
    picked = Signal()

    def __init__(
        self, entry: Entry, context: Context, width: int, margins: QMargins, parent: QWidget
    ):
        super().__init__(parent)
        self.entry = entry
        self.context = context
        self.margins = margins
        self.is_selected = False
        self.number: int | None = None      # which of the picked ones it is
        self._is_pointed_at = False
        self._pressed_at: QPoint | None = None
        self._pill: Pill | None = None
        self.face = CardFace(entry)
        self.set_card_width(width)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(self._said())

    def _said(self) -> str:
        title = text_of(self.entry) or self.context.catalog.title_of(self.entry)
        return ", ".join(
            (title, kind_name(kind_of(self.entry)), how_long_ago(taken_at(self.entry)))
        )

    def set_card_width(self, width: int) -> None:
        self._card = QSize(width, card_height(width))
        self.resize(self._card.grownBy(self.margins))
        if self._pill is not None:
            self._place_pill()

    # -- where its parts are, in this widget's logical pixels ---------------

    def card_rect(self) -> QRectF:
        return QRectF(
            self.margins.left(), self.margins.top(), self._card.width(), self._card.height()
        )

    def thumb_rect(self) -> QRectF:
        return self.card_rect().adjusted(CARD_PAD, CARD_PAD, -CARD_PAD, -FOOTER_H)

    def _tilt(self) -> QTransform:
        """How the card is turned in its widget; one that hangs says how."""
        return QTransform()

    # -- the actions on it -------------------------------------------------

    @property
    def pill(self) -> Pill:
        """Made when first wanted: most of a hundred cards are never pointed at."""
        if self._pill is None:
            actions = actions_for(self.entry, can_float=self.context.can_float)
            pinned = self.context.catalog.is_pinned(self.entry)
            self._pill = Pill(actions, pinned, self)
            self._pill.asked.connect(self.acted)
            self._pill.hide()
            self._place_pill()
        return self._pill

    @property
    def buttons(self):
        return self.pill.buttons

    @property
    def has_actions_showing(self) -> bool:
        return self._pill is not None and not self._pill.isHidden()

    def _place_pill(self) -> None:
        thumb = self.thumb_rect()
        size = self._pill.size()
        centre = self._tilt().map(thumb.topRight())
        self._pill.move(
            round(centre.x() - PILL_IN - size.width()), round(centre.y() + PILL_IN)
        )

    def _show_pill(self) -> None:
        wanted = self.is_selected or self._is_pointed_at
        if wanted:
            self.pill.show()
            self._place_pill()
        elif self._pill is not None:
            self._pill.hide()
        self.update()

    def set_selected(self, selected: bool) -> None:
        self.is_selected = selected
        self._show_pill()

    def show_picked(self, number: int | None) -> None:
        self.number = number
        self.update()

    # -- events ------------------------------------------------------------

    def enterEvent(self, event) -> None:
        self._is_pointed_at = True
        self._show_pill()

    def leaveEvent(self, event) -> None:
        self._is_pointed_at = False
        self._show_pill()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._is_pointed_at = False

    def mousePressEvent(self, event: QMouseEvent) -> None:
        # Taken, or it would count as a click beside it all, which closes it.
        event.accept()
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed_at = event.position().toPoint()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        event.accept()
        if self._pressed_at is None:
            return
        moved = event.position().toPoint() - self._pressed_at
        if moved.manhattanLength() >= QApplication.startDragDistance():
            # Its release goes to the drag, and is not a click.
            self._pressed_at = None
            self.dragged.emit()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        event.accept()
        if event.button() != Qt.MouseButton.LeftButton or self._pressed_at is None:
            return
        self._pressed_at = None
        if not self.rect().contains(event.position().toPoint()):
            return
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.picked.emit()
        else:
            self.clicked.emit()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        event.accept()
        if not event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.opened.emit()

    # -- paint -------------------------------------------------------------

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        self._paint(painter)
        painter.end()

    def _paint(self, painter: QPainter) -> None:
        painter.setTransform(self._tilt(), True)
        card = self.card_rect()
        shadow(painter, card, CARD_RADIUS, min(10, self.margins.left()), 6)
        rounded(painter, card, CARD_RADIUS, PANEL)
        self._paint_ring(painter, card)
        thumb = self.thumb_rect()
        self.face.paint(painter, thumb, self.context.thumbnails.of(self.entry))
        if kind_of(self.entry) == RECORDING:
            paint_duration(painter, thumb, self.context.catalog.duration_of(self.entry))
        footer = QRectF(thumb.left(), thumb.bottom(), thumb.width(), FOOTER_H)
        paint_footer(painter, footer, self.entry, self.context.catalog)
        if self.number is not None:
            self._paint_number(painter, thumb)

    def _paint_ring(self, painter: QPainter, card: QRectF) -> None:
        if self.number is not None:
            ring(painter, card, CARD_RADIUS, MULTI, 2)
        elif self.is_selected:
            ring(painter, card, CARD_RADIUS, tokens.Color.ACCENT, 2)
        else:
            ring(painter, card, CARD_RADIUS, faded("#ffffff", 0.08))

    def _paint_number(self, painter: QPainter, thumb: QRectF) -> None:
        """Which of the picked ones it is: the order they are joined in."""
        mark = QRectF(thumb.left() + 6, thumb.top() + 6, PICK_MARK, PICK_MARK)
        rounded(painter, mark, PICK_MARK / 2, MULTI)
        painter.setPen(QColor("#111316"))
        painter.setFont(ui_font(12.0, 700))
        painter.drawText(mark, Qt.AlignmentFlag.AlignCenter, str(self.number))
