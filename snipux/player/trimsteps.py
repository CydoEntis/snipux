"""Changes to the trim, taken back by Ctrl+Z in turn with the marks'.

One history for both, the store's: a cut made after a mark was drawn is
the first thing an undo takes back, and the mark the second. Two histories
would each answer Ctrl+Z, and only one of them could be right.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from PySide6.QtCore import QObject, Signal

from ..marks import MarkStore
from .speed import Stretch
from .trim import TrimState


@dataclass(frozen=True)
class _Kept:
    """What a step changes, all in source time. Not where the playhead is:
    an undo is of an edit, not of where it was watched from."""

    start: float
    end: float
    cuts: tuple[tuple[float, float], ...]
    stretches: tuple[Stretch, ...]

    @classmethod
    def of(cls, trim: TrimState) -> _Kept:
        return cls(trim.start, trim.end, tuple(trim.cuts), tuple(trim.stretches))

    def put(self, trim: TrimState) -> None:
        trim.start, trim.end = self.start, self.end
        trim.cuts, trim.stretches = list(self.cuts), list(self.stretches)


class _Step:
    def __init__(self, trim: TrimState, before: _Kept, after: _Kept, done: Callable):
        self._trim, self._before, self._after, self._done = trim, before, after, done

    def undo(self) -> None:
        self._before.put(self._trim)
        self._done()

    def redo(self) -> None:
        self._after.put(self._trim)
        self._done()


class TrimHistory(QObject):
    # An undo or a redo has changed the trim.
    restored = Signal()

    def __init__(self, trim: TrimState, store: MarkStore, parent: QObject | None = None):
        super().__init__(parent)
        self._trim = trim
        self._store = store

    @contextmanager
    def step(self) -> Iterator[None]:
        """Whatever the trim is changed to inside this is one step, or none
        where it is not changed at all."""
        before = self.snapshot()
        yield
        self.record_since(before)

    def snapshot(self) -> _Kept:
        """The trim as it is, for `record_since` once a drag is over."""
        return _Kept.of(self._trim)

    def record_since(self, before: _Kept) -> None:
        after = _Kept.of(self._trim)
        if after != before:
            self._store.record_other(
                _Step(self._trim, before, after, self.restored.emit)
            )
