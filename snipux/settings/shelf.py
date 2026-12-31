"""The pages of Settings, each made when it is first asked for."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping

from PySide6.QtWidgets import QScrollArea, QStackedWidget

from .page import Page
from .writer import Writer


class Shelf(Mapping[str, Page]):
    """By their identifiers. All of them made at once took a second, in which
    Settings was asked for and nothing came."""

    def __init__(
        self, kinds: list[type[Page]], writer: Writer, stack: QStackedWidget,
        scrolling: Callable[[Page], QScrollArea], on_made: Callable[[Page], None],
    ):
        self._kinds = {kind.identifier: kind for kind in kinds}
        self._writer = writer
        self._stack = stack
        self._scrolling = scrolling
        self._on_made = on_made
        self._made: dict[str, Page] = {}
        self._scrolls: dict[str, QScrollArea] = {}

    def __getitem__(self, identifier: str) -> Page:
        if identifier not in self._made:
            page = self._kinds[identifier](self._writer)
            self._made[identifier] = page
            self._scrolls[identifier] = self._scrolling(page)
            self._stack.addWidget(self._scrolls[identifier])
            self._on_made(page)
        return self._made[identifier]

    def __contains__(self, identifier: object) -> bool:
        return identifier in self._kinds

    def __iter__(self) -> Iterator[str]:
        return iter(self._kinds)

    def __len__(self) -> int:
        return len(self._kinds)

    @property
    def made(self) -> list[Page]:
        """Those there are so far."""
        return list(self._made.values())

    def scroll_of(self, identifier: str) -> QScrollArea:
        self[identifier]
        return self._scrolls[identifier]
