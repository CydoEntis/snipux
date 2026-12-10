"""One drag of a mark, by its body or by a handle."""

from __future__ import annotations

from PySide6.QtCore import QPointF

from snipux import markedit, shapes
from snipux.marks import MarkStore

# How far a press has to move before it is a drag rather than a click.
_DRAG_PX = 3.0


class MarkDrag:
    def __init__(
        self, mark: shapes.Shape, handle: str, pressed: QPointF, number: int, was_selected: bool
    ):
        # As it was at the press, and as it is now.
        self.origin = self.mark = mark
        # "" for the whole mark.
        self.handle = handle
        self.was_selected = was_selected
        self.moved = False
        self._pressed = pressed
        # Every step of this drag is one step of undo, and no other drag's.
        self._merging = f"drag {number}"

    def to(self, pos: QPointF) -> shapes.Shape | None:
        """The mark as dragged to `pos`, or None while it is still a click,
        or would be shrunk to nothing."""
        by = pos - self._pressed
        if not self.moved and by.manhattanLength() < _DRAG_PX:
            return None
        self.moved = True
        if self.handle:
            changed = markedit.resized(self.origin, self.handle, pos)
        else:
            changed = markedit.moved(self.origin, by)
        return changed if shapes.finalize_mark(changed) is not None else None

    def put(self, store: MarkStore, changed: shapes.Shape) -> None:
        old, self.mark = self.mark, changed
        store.replace(old, changed, merging=self._merging)
