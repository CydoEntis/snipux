"""The marks on the live screen, and how far each has faded."""

from __future__ import annotations

import time
from typing import Callable

from PyQt6.QtCore import QObject, pyqtSignal

from snipux.marks import MarkStore
from snipux.shapes import Shape

# Like a laser pointer: long enough to talk about a mark, then out of the
# way of the next. Seconds.
HOLD_S = 2.5
FADE_S = 1.0


class LiveInk(QObject):
    """A `MarkStore` and when each of its marks was drawn.

    A mark that has faded stays in the store until every mark has, and then
    they all go, history and all: undo after that would bring back something
    the user had already watched disappear. A mark that comes back by undo
    counts as drawn again, or it would come back invisible.
    """

    changed = pyqtSignal()

    def __init__(self, clock: Callable[[], float] = time.monotonic, parent=None):
        """`clock` is seconds from anywhere, steadily up; tests pass their own."""
        super().__init__(parent)
        self.store = MarkStore(self)
        self.fades = True
        self._clock = clock
        # By id: shapes are dataclasses, and two equal marks are two marks.
        self._drawn_at: dict[int, float] = {}
        self.store.changed.connect(self._stamp)

    def add(self, shape: Shape) -> None:
        self.store.add(shape)

    def undo(self) -> None:
        self.store.undo()

    def clear(self) -> None:
        self.store.clear()

    def set_fades(self, fades: bool) -> None:
        """Turned back on, what is there gets its few seconds from now."""
        self.fades = fades
        if fades:
            now = self._clock()
            self._drawn_at = {key: now for key in self._drawn_at}
        self.changed.emit()

    def strength(self, mark: Shape) -> float:
        """1 at full strength, 0 gone."""
        if not self.fades:
            return 1.0
        now = self._clock()
        age = now - self._drawn_at.get(id(mark), now)
        return max(0.0, min(1.0, 1.0 - (age - HOLD_S) / FADE_S))

    def shown(self) -> list[tuple[Shape, float]]:
        """Every mark that can still be seen, in paint order, with its strength."""
        marks = ((mark, self.strength(mark)) for mark in self.store.marks)
        return [(mark, strength) for mark, strength in marks if strength > 0]

    def is_fading(self) -> bool:
        """Whether anything will look different a moment from now."""
        return self.fades and bool(self.store)

    def tick(self) -> None:
        """A moment has passed: let go of what has all faded, and say so."""
        if self.fades and self.store and not self.shown():
            self.store.reset()
        self.changed.emit()

    def _stamp(self) -> None:
        now = self._clock()
        self._drawn_at = {
            id(mark): self._drawn_at.get(id(mark), now) for mark in self.store.marks
        }
        self.changed.emit()
