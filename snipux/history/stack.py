"""The stack: the same cards one above the other, down one side of the screen."""

from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QWheelEvent
from PySide6.QtWidgets import QWidget

from ..design import tokens
from ..i18n import tr
from ..winchrome import ui_font
from .card import Context
from .entries import Entry
from .metrics import (
    SEARCH_H, STACK_EDGE, STACK_FOOT_H, STACK_GAP, STACK_HEAD_H, STACK_HINT, STACK_PAD,
    STACK_SCRIM_ALPHA, STACK_W,
)
from .rail import Rail
from .stackcard import StackCard

_RADIUS = 12
_THUMB_W = 4


class Stack(Rail):
    """A strip as tall as the screen. The rest of this widget is see-through
    and left for whoever holds it."""

    SCRIM_ALPHA = STACK_SCRIM_ALPHA
    HAS_TOP_BAR = False
    BLURS_BEHIND = False

    def __init__(self, context: Context, parent: QWidget):
        super().__init__(context, parent)
        self._area: QRect | None = None
        self._on_left = False
        self._offset = 0
        self._search: QWidget | None = None
        # How much of the bottom of it something else is over.
        self.covered = 0
        self.strip = _Strip(self)
        # What the cards are cut off at.
        self._window = QWidget(self.strip)

    def keep_to(self, area: QRect | None, *, on_left: bool) -> None:
        """Stay inside `area`, in this widget's own logical pixels, or all of
        this widget for None, against one side of it."""
        self._area = area
        self._on_left = on_left
        self._place_strip()

    def take_search(self, search: QWidget) -> None:
        self._search = search
        search.setParent(self.strip)
        search.show()
        self._place_search()

    def _place_search(self) -> None:
        if self._search is None:
            return
        left = STACK_W // 3
        self._search.setGeometry(
            left, (STACK_HEAD_H - SEARCH_H) // 2,
            self.strip.width() - left - STACK_PAD, SEARCH_H,
        )
        self._search.raise_()

    def _place_strip(self) -> None:
        area = self.rect() if self._area is None else self.rect() & self._area
        area = area.adjusted(STACK_EDGE, STACK_EDGE, -STACK_EDGE, -STACK_EDGE)
        strip = QRect(area)
        strip.setWidth(min(STACK_W, area.width()))
        if not self._on_left:
            strip.moveRight(area.right())
        self.strip.setGeometry(strip)
        self._window.setGeometry(
            0, STACK_HEAD_H, strip.width(), max(0, strip.height() - STACK_HEAD_H - STACK_FOOT_H)
        )
        self._arrange()
        self._place_search()

    def _make_card(self, entry: Entry, place: int) -> StackCard:
        return StackCard(entry, self.context, STACK_W - 2 * STACK_PAD, self._window)

    def hang(self, entries: list[Entry], *, falls: bool = True) -> None:
        super().hang(entries, falls=falls)
        self.pull(0)

    # -- down the strip ----------------------------------------------------

    def _length(self) -> int:
        return sum(card.height() + STACK_GAP for card in self.cards)

    def _arrange(self) -> None:
        y = -self._offset
        for card in self.cards:
            card.move(STACK_PAD, y)
            y += card.height() + STACK_GAP
        self.strip.update()

    def _furthest(self) -> int:
        return max(0, self._length() + self.covered - self._window.height())

    def pull(self, by: int) -> None:
        self._offset = max(0, min(self._offset + by, self._furthest()))
        self._arrange()

    def _reveal(self, card: StackCard) -> None:
        top, bottom = card.y(), card.y() + card.height() + STACK_GAP + self.covered
        self.pull(min(top, 0) or max(bottom - self._window.height(), 0))

    def thumb_rect(self) -> QRectF | None:
        """The scroll bar's, in the strip, or None where everything fits."""
        furthest, room = self._furthest(), self._window.height()
        if not furthest:
            return None
        tall = room * room / (self._length() + self.covered)
        top = STACK_HEAD_H + (room - tall) * self._offset / furthest
        return QRectF(self.strip.width() - _THUMB_W - 3, top, _THUMB_W, tall)

    # -- events ------------------------------------------------------------

    def wheelEvent(self, event: QWheelEvent) -> None:
        turned = event.angleDelta()
        self.pull(-(turned.y() or turned.x()))
        event.accept()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._place_strip()
        self.reveal_selected()


class _Strip(QWidget):
    """What the cards are on. A click on it, between them, is nobody's."""

    def __init__(self, stack: Stack):
        super().__init__(stack)
        self._stack = stack

    def mousePressEvent(self, event: QMouseEvent) -> None:
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        event.accept()

    def paintEvent(self, event) -> None:
        win = tokens.Win
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QColor(win.BORDER))
        painter.setBrush(QColor(win.WINDOW_BG))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), _RADIUS, _RADIUS)
        self._paint_text(painter)
        thumb = self._stack.thumb_rect()
        if thumb is not None:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(win.CONTROL_BORDER_HOVER))
            painter.drawRoundedRect(thumb, _THUMB_W / 2, _THUMB_W / 2)
        painter.end()

    def _paint_text(self, painter: QPainter) -> None:
        win, middle = tokens.Win, Qt.AlignmentFlag.AlignCenter
        wide = self.width() - 2 * STACK_PAD
        painter.setPen(QColor(win.TEXT_PRIMARY))
        painter.setFont(ui_font(14.0, 600))
        painter.drawText(
            STACK_PAD, 0, wide, STACK_HEAD_H,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, tr("Recents"),
        )
        painter.setPen(QColor(win.TEXT_MUTED))
        painter.setFont(ui_font(11.0, 400))
        painter.drawText(
            STACK_PAD, self.height() - STACK_FOOT_H, wide, STACK_FOOT_H, middle,
            painter.fontMetrics().elidedText(STACK_HINT, Qt.TextElideMode.ElideRight, wide),
        )
        if not self._stack.cards:
            painter.setFont(ui_font(12.5, 400))
            room = self.rect().adjusted(STACK_PAD, STACK_HEAD_H, -STACK_PAD, -STACK_FOOT_H)
            painter.drawText(room, int(middle) | int(Qt.TextFlag.TextWordWrap), self._stack.empty)
