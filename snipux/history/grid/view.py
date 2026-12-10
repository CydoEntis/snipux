"""The grid, under the top bar."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QWheelEvent
from PySide6.QtWidgets import QWidget

from ...winchrome import ui_font
from ..card import Context
from ..entries import Entry
from ..metrics import CHIPS_TOP, GRID_SIDE, GRID_TOP, KEY_EDGE, SCRIM_ALPHA, TEXT_QUIET
from ..paint import rounded
from ..rail import Rail
from .card import MARGINS, GridCard
from .chips import FilterChips
from .layout import Placed, place

_BAR_W = 4


class Grid(Rail):
    SCRIM_ALPHA = SCRIM_ALPHA

    filtered = Signal()     # another filter was chosen

    def __init__(self, context: Context, parent: QWidget):
        super().__init__(context, parent)
        self._offset = 0
        # What scrolls is cut off here.
        self.content = _Content(self)
        self.chips = FilterChips(self.content)
        self.chips.chosen.connect(self._on_filter)
        self.placed: Placed = place([], 1)

    def _on_filter(self, _name: str) -> None:
        self._offset = 0
        self.filtered.emit()

    @property
    def columns(self) -> int:
        return self.placed.columns

    def _make_card(self, entry: Entry, place_: int) -> GridCard:
        return GridCard(entry, self.context, self.placed.card_width, self.content)

    def hang(self, entries: list[Entry], *, falls: bool = True) -> None:
        # Before the cards are made: it says how wide they are.
        self.placed = place(entries, self.width())
        super().hang(entries, falls=falls)
        self.scroll_by(0)

    def _arrange(self) -> None:
        for card, at in zip(self.cards, self.placed.cards):
            card.move(at.x() - MARGINS.left(), at.y() - MARGINS.top() - self._offset)
        self.chips.move((self.width() - self.chips.width()) // 2, CHIPS_TOP - self._offset)
        self.chips.raise_()
        self.content.update()

    # -- scrolling ---------------------------------------------------------

    def _furthest(self) -> int:
        return max(0, self.placed.height - self.content.height())

    def scroll_by(self, by: int) -> None:
        self._offset = max(0, min(self._offset + by, self._furthest()))
        self._arrange()

    @property
    def offset(self) -> int:
        return self._offset

    def _reveal(self, card: GridCard) -> None:
        at = self.placed.cards[self.cards.index(card)]
        # With its heading, or the chips at the very top.
        top = at.y() - 56
        bottom = at.y() + card.card_rect().height() + 70
        if top < self._offset:
            self.scroll_by(int(top - self._offset))
        elif bottom > self._offset + self.content.height():
            self.scroll_by(int(bottom - self._offset - self.content.height()))

    def wheelEvent(self, event: QWheelEvent) -> None:
        self.scroll_by(-event.angleDelta().y())
        event.accept()

    # -- rows --------------------------------------------------------------

    def step_row(self, by: int) -> None:
        """To the nearest card across in the row above or below, headings or
        no."""
        place_ = self._place_of(self.selected)
        if place_ is None:
            self.step(0)
            return
        here = self.placed.cards[place_]
        rows = sorted({at.y() for at in self.placed.cards if (at.y() - here.y()) * by > 0})
        if not rows:
            return
        row = rows[0] if by > 0 else rows[-1]
        nearest = min(
            (n for n, at in enumerate(self.placed.cards) if at.y() == row),
            key=lambda n: abs(self.placed.cards[n].x() - here.x()),
        )
        self.select(self.cards[nearest].entry)

    # -- events ------------------------------------------------------------

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.content.setGeometry(0, GRID_TOP, self.width(), max(0, self.height() - GRID_TOP))
        self.hang(self.entries, falls=False)
        self.reveal_selected()


class _Content(QWidget):
    """Paints the headings. A click beside the cards is left for the overlay."""

    def __init__(self, grid: Grid):
        super().__init__(grid)
        self._grid = grid

    def paintEvent(self, event) -> None:
        grid = self._grid
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = ui_font(12.0, 600)
        font.setCapitalization(QFont.Capitalization.AllUppercase)
        font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 106)
        painter.setFont(font)
        painter.setPen(QColor(TEXT_QUIET))
        for top, text in grid.placed.headings:
            painter.drawText(
                QRectF(GRID_SIDE, top + 22 - grid.offset, self.width(), 16),
                Qt.AlignmentFlag.AlignVCenter, text,
            )
        if not grid.cards:
            painter.setFont(ui_font(14.0, 500))
            painter.drawText(
                QRectF(0, 120, self.width(), 40), Qt.AlignmentFlag.AlignCenter, grid.empty
            )
        self._paint_scroll_bar(painter)
        painter.end()

    def _paint_scroll_bar(self, painter: QPainter) -> None:
        grid = self._grid
        furthest = max(0, grid.placed.height - self.height())
        if not furthest:
            return
        tall = self.height() * self.height() / grid.placed.height
        top = (self.height() - tall) * grid.offset / furthest
        rounded(painter, QRectF(self.width() - 10, top, _BAR_W, tall), _BAR_W / 2, KEY_EDGE)
