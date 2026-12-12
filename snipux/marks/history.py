"""What has been done to a list of marks, and how each thing is taken back."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from snipux.shapes import Shape


@dataclass(frozen=True)
class MarkAction:
    """One entry in a `MarkStore`'s history.

    `kind` is `'replace'` for a mark changed where it is, with `shape` its
    (before, after, what `MarkStore.replace` was merging),
    `'add'` for a mark that was appended, `'restack'` for one moved in
    draw order from `index` to `shape`'s (to, mark), `'add_all'` for several
    appended together, `'erase'` for one that was removed, `'clear'` for
    the whole list emptied in one step, or `'other'` for a change to the
    document that is not to its marks, whose `shape` takes itself back with
    `undo()` and does itself again with `redo()`. `index` is the position in draw
    order the action happened at -- for `'add_all'` the first of the batch,
    and unused for `'clear'`, which always empties and restores the entire
    list. `shape` is the single `Shape` for `'add'`/`'erase'`, or a tuple
    for `'add_all'` (the batch) and `'clear'` (every mark that was on
    screen).

    Carrying the index is what lets an undone erase go back exactly where
    it was rather than on the end: an erase can remove from the middle of
    the list, unlike an add, which always appends.
    """

    kind: str
    index: int
    shape: object


def _insert_batch(marks: list[Shape], action: MarkAction) -> None:
    marks[action.index : action.index] = list(action.shape)


def _delete_batch(marks: list[Shape], action: MarkAction) -> None:
    del marks[action.index : action.index + len(action.shape)]


def _insert(marks: list[Shape], action: MarkAction) -> None:
    marks.insert(action.index, action.shape)


def _pop(marks: list[Shape], action: MarkAction) -> None:
    marks.pop(action.index)


def _put_before(marks: list[Shape], action: MarkAction) -> None:
    marks[action.index] = action.shape[0]


def _put_after(marks: list[Shape], action: MarkAction) -> None:
    marks[action.index] = action.shape[1]


def _restore_all(marks: list[Shape], action: MarkAction) -> None:
    marks[:] = action.shape


def _empty(marks: list[Shape], action: MarkAction) -> None:
    marks.clear()


def _restack_back(marks: list[Shape], action: MarkAction) -> None:
    to, mark = action.shape
    marks.insert(action.index, marks.pop(to))


def _restack(marks: list[Shape], action: MarkAction) -> None:
    to, mark = action.shape
    marks.insert(to, marks.pop(action.index))


def _undo_other(marks: list[Shape], action: MarkAction) -> None:
    action.shape.undo()


def _redo_other(marks: list[Shape], action: MarkAction) -> None:
    action.shape.redo()


_Step = Callable[[list[Shape], MarkAction], None]

# Per `MarkAction.kind`, what inverts it and what replays it.
_UNDO: dict[str, _Step] = {
    "add": _pop,
    "add_all": _delete_batch,
    "erase": _insert,
    "replace": _put_before,
    "clear": _restore_all,
    "restack": _restack_back,
    "other": _undo_other,
}
_REDO: dict[str, _Step] = {
    "add": _insert,
    "add_all": _insert_batch,
    "erase": _pop,
    "replace": _put_after,
    "clear": _empty,
    "restack": _restack,
    "other": _redo_other,
}


class MarkHistory:
    """The undo and redo stacks of one list of marks, which its owner keeps
    and hands over to have a step taken back or replayed on."""

    def __init__(self) -> None:
        self._undo: list[MarkAction] = []
        self._redo: list[MarkAction] = []

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def record(self, action: MarkAction) -> None:
        """Add a step just taken. Whatever was undone becomes unreachable by
        redo, the same as any ordinary history."""
        self._undo.append(action)
        self._redo.clear()

    def record_replace(self, index: int, old: Shape, new: Shape, merging: str) -> None:
        """Record `new` put where `old` was, carrying on the newest step
        rather than following it when that was the same change -- the same
        `merging` -- and ended on `old`."""
        first = old
        last = self._undo[-1] if self._undo else None
        if (
            merging
            and last is not None
            and last.kind == "replace"
            and last.shape[1] is old
            and last.shape[2] == merging
        ):
            self._undo.pop()
            first = last.shape[0]
        self.record(MarkAction("replace", index, (first, new, merging)))

    def restart(self, kept: tuple[Shape, ...]) -> None:
        """Drop everything but one step: that `kept` was added. Every older
        one holds indexes into a list that no longer exists."""
        self._undo = [MarkAction("add_all", 0, kept)] if kept else []
        self._redo = []

    def undo(self, marks: list[Shape]) -> bool:
        """Invert the newest step on `marks`. False with nothing to undo."""
        if not self._undo:
            return False
        action = self._undo.pop()
        _UNDO[action.kind](marks, action)
        self._redo.append(action)
        return True

    def redo(self, marks: list[Shape]) -> bool:
        """Replay the newest undone step. The exact mirror of `undo`."""
        if not self._redo:
            return False
        action = self._redo.pop()
        _REDO[action.kind](marks, action)
        self._undo.append(action)
        return True
