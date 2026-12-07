"""The stack: the same cards one above the other, down one side of the screen."""

from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPainter
from PySide6.QtWidgets import QWidget

from ..design import tokens
from ..i18n import tr
from ..winchrome import ui_font
from .entries import Entry
from .metrics import (
    SEARCH_H,
    STACK_EDGE,
    STACK_FOOT_H,
    STACK_GAP,
    STACK_HEAD_H,
    STACK_HINT,
    STACK_PAD,
    STACK_SCRIM_ALPHA,
    STACK_W,
)
from .rail import Rail
from .stackcard import StackCard

_RADIUS = 12
_THUMB_W = 4


class Stack(Rail):
    """A strip as tall as the screen. The rest of this widget is see-through
    and left for whoever holds it."""

    SCRIM_ALPHA = STACK_SCRIM_ALPHA

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self._area: QRect | None = None
        self._on_left = False
        self.strip = _Strip(self)
        # What the cards are cut off at.
        self._window = QWidget(self.strip)

    def keep_to(self, area: QRect, *, on_left: bool) -> None:
        """Stay inside `area`, in this widget's own logical pixels, against one
        side of it."""
        self._area = area
        self._on_left = on_left
        self._place_strip()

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
        self.place_carried()

    def _carrier(self) -> QWidget:
        return self.strip

    def _search_rect(self) -> QRect:
        left = STACK_W // 3
        return QRect(
            left, (STACK_HEAD_H - SEARCH_H) // 2,
            self.strip.width() - left - STACK_PAD, SEARCH_H,
        )

    def _bar_bottom(self) -> int:
        return self.strip.height() - STACK_FOOT_H

    def _make_card(self, entry: Entry, place: int) -> StackCard:
        return StackCard(entry, self._window.width() - 2 * STACK_PAD, self._window)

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
        return max(0, self._length() + self._covered() - self._window.height())

    def _covered(self) -> int:
        """How much of the end of it what is over it hides."""
        return 0 if self._bar is None or self._bar.isHidden() else self._bar.height()

    def _out_of_view(self, card: StackCard) -> int:
        top, bottom = card.y(), card.y() + card.height() + STACK_GAP
        return min(top, 0) or max(bottom - self._window.height(), 0)

    def thumb_rect(self) -> QRectF | None:
        """The scroll bar's, in the strip, or None where everything fits."""
        furthest, room = self._furthest(), self._window.height()
        if not furthest:
            return None
        tall = room * room / (self._length() + self._covered())
        top = STACK_HEAD_H + (room - tall) * self._offset / furthest
        return QRectF(self.strip.width() - _THUMB_W - 3, top, _THUMB_W, tall)

    # -- events ------------------------------------------------------------

    def resizeEvent(self, event) -> None:
        self._place_strip()
        super().resizeEvent(event)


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
