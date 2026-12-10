"""Search: every page's settings in one flat list, filtered."""

from __future__ import annotations

from typing import Iterable, NamedTuple

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QAbstractButton, QHBoxLayout, QVBoxLayout, QWidget

from ..i18n import ntr, tr
from . import kit
from .kit import palette


class Entry(NamedTuple):
    label: str
    page: str        # its identifier
    page_name: str


def index_of(pages: Iterable) -> list[Entry]:
    return [Entry(text, page.identifier, page.name) for page in pages for text in page.search]


def matching(index: list[Entry], query: str) -> list[Entry]:
    wanted = query.strip().casefold()
    return [entry for entry in index if wanted in entry.label.casefold()]


class _Result(kit.ChoiceButton):
    def __init__(self, entry: Entry):
        super().__init__(entry.page, entry.label, entry.page_name)
        self.setCheckable(False)
        self.setAutoExclusive(False)
        self.entry = entry
        row = QHBoxLayout(self)
        row.setContentsMargins(
            palette.ROW_PAD_H, palette.ROW_PAD_V, palette.ROW_PAD_H, palette.ROW_PAD_V
        )
        row.setSpacing(12)
        row.addWidget(kit.label(entry.label), 1)
        where = kit.description(entry.page_name)
        where.setWordWrap(False)
        row.addWidget(where)

    def card_fill(self) -> str | None:
        return palette.BG_GROUP_SELECTED if self.underMouse() else None

    def enterEvent(self, event) -> None:
        self.parentWidget().update()

    def leaveEvent(self, event) -> None:
        self.parentWidget().update()

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.keyboard_focus:
            kit.paint_ring(painter, QRectF(self.rect()).adjusted(3, 3, -3, -3), 7)
        painter.end()


class SearchResults(QWidget):
    chosen = Signal(str)     # the page to open

    def __init__(self, index: list[Entry]):
        super().__init__()
        self._index = index
        self.title = kit.title("")
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.count = kit.subtitle("")
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(0, 0, 0, 0)
        self.column.setSpacing(6)
        self.column.addWidget(self.title)
        self.column.addWidget(self.count)
        self.column.addSpacing(14)
        self.card: kit.Card | None = None
        self.rows: list[QAbstractButton] = []
        self.column.addStretch(1)

    def show_for(self, query: str) -> None:
        found = matching(self._index, query)
        self.title.setText(tr("Results for “{query}”", query=query.strip()))
        self.count.setText(ntr("{n} setting", "{n} settings", len(found)))
        self._replace_card(found)

    def open_first(self) -> None:
        if self.rows:
            self.rows[0].click()

    def _replace_card(self, found: list[Entry]) -> None:
        if self.card is not None:
            self.card.hide()
            self.card.setParent(None)
            self.card.deleteLater()
        self.rows = [_Result(entry) for entry in found]
        for row in self.rows:
            row.clicked.connect(lambda _on=False, page=row.value: self.chosen.emit(page))
        if self.rows:
            self.card = kit.Card(*self.rows)
        else:
            nothing = kit.description(tr("Nothing matches. Try “folder”, “tray” or “GIF”."))
            self.card = kit.Card(nothing, padding=(24, 18))
        self.column.insertWidget(3, self.card)
