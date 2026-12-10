"""Several of the recents picked, and what is made of them: one picture of
them all, or what changed between two."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QStackedLayout, QWidget

from .combining import CombinePage, Picked, PickedBar
from .comparing import ComparePage
from .entries import Entry


class Making(QObject):
    """Owns the picks and the two pages, which take the view's place."""

    changed = Signal()          # which are picked
    switched = Signal()         # a page went up, or came down

    def __init__(self, pages: QStackedLayout, bar: PickedBar, window: QWidget):
        super().__init__(window)
        self._pages = pages
        self.picked = Picked()
        self.combining = CombinePage(window)
        self.comparing = ComparePage(window)
        for page in (self.combining, self.comparing):
            page.left.connect(self.back)
            pages.addWidget(page)
        bar.joining.connect(self.join)
        bar.comparing.connect(self.compare)
        bar.cleared.connect(self.clear)

    @property
    def is_combining(self) -> bool:
        return self._pages.currentWidget() is self.combining

    @property
    def is_comparing(self) -> bool:
        return self._pages.currentWidget() is self.comparing

    @property
    def is_up(self) -> bool:
        """Showing what several make, where keys for one mean nothing."""
        return self.is_combining or self.is_comparing

    def toggle(self, entry: Entry) -> None:
        self.picked.toggle(entry)
        self._after_change()

    def clear(self) -> None:
        self.picked.clear()
        self._after_change()

    def keep_only(self, entries: list[Entry]) -> None:
        self.picked.keep_only(entries)
        self._after_change()

    def _after_change(self) -> None:
        count = len(self.picked.entries)
        if (self.is_combining and count < 2) or (self.is_comparing and count != 2):
            self.back()
        self.changed.emit()

    def join(self) -> None:
        if self.combining.show_joined(self.picked.entries):
            self._show(self.combining)

    def compare(self) -> None:
        if len(self.picked.entries) == 2:
            self.comparing.compare(self.picked.entries)
            self._show(self.comparing)

    def back(self) -> None:
        self.comparing.stop()
        self._pages.setCurrentIndex(0)
        self.switched.emit()

    def copy(self) -> None:
        page = self.combining if self.is_combining else self.comparing
        page.copy()

    def _show(self, page: QWidget) -> None:
        self._pages.setCurrentWidget(page)
        self.switched.emit()
