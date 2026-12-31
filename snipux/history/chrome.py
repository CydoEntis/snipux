"""What floats over a view: the top bar or the stack's search box, the hint,
the bar for picked ones and the toast. Where each goes for the view showing."""

from __future__ import annotations

from PySide6.QtCore import QRect
from PySide6.QtWidgets import QWidget

from .combining import PickedBar
from .hint import Hint
from .metrics import (
    STACK_FOOT_H,
    STACK_PAD,
    TOAST_ABOVE_PICKED,
    TOAST_BOTTOM,
    TOAST_SIDE,
    TOAST_TOP,
)
from .rail import Rail
from .search import SearchBox
from .stack import Stack
from .toast import Toast
from .topbar import TopBar


class Chrome:
    def __init__(self, window: QWidget):
        self._window = window
        self.topbar = TopBar(window)
        self.search = SearchBox(window)
        self.hint = Hint(window)
        self.bar = PickedBar(window)
        self.toast = Toast(window)
        self._rail: Rail | None = None
        self._shown = True

    def attach(self, rail: Rail, view: str) -> None:
        """For `rail`, which is showing `view`."""
        self._rail = rail
        if isinstance(rail, Stack):
            rail.take_search(self.search)
        else:
            self.search.setParent(self.topbar)
            self.topbar.take_search(self.search)
            self.topbar.switch.show_view(view)
            self.hint.show_view(view)
        self.show(self._shown)

    def show(self, shown: bool) -> None:
        """Away while several are being made into one: nothing here applies."""
        self._shown = shown
        has_bar = shown and self._rail is not None and self._rail.HAS_TOP_BAR
        self.topbar.setVisible(has_bar)
        self.hint.setVisible(has_bar)
        self.bar.setVisible(shown and self.bar.count > 0)
        self.place()

    def show_picked(self, count: int) -> None:
        self.bar.show_count(count)
        self.bar.setVisible(self._shown and count > 0)
        self.place()

    def place(self) -> None:
        window = self._window
        self.topbar.place()
        self.hint.place()
        # What the desktop's own bars leave of the window.
        room = window.contentsRect()
        middle, bottom = room.center().x() + 1, room.y() + room.height()
        stack = self._rail if isinstance(self._rail, Stack) else None
        if stack is not None:
            strip = stack.strip.geometry().translated(room.topLeft())
            middle, bottom = strip.center().x(), strip.bottom()
        picking = self.bar.count > 0
        self.bar.keep_to(middle, bottom - (STACK_FOOT_H if stack else TOAST_BOTTOM))
        if stack is not None:
            stack.covered = self.bar.height() if picking else 0
        lift = TOAST_ABOVE_PICKED if picking else TOAST_BOTTOM
        across = strip if stack is not None else room
        side = STACK_PAD if stack is not None else TOAST_SIDE
        top = across.y() + TOAST_TOP
        self.toast.keep_in(
            QRect(across.x() + side, top, across.width() - 2 * side, bottom - lift - top)
        )
        for widget in (self.topbar, self.hint, self.bar, self.toast):
            widget.raise_()
