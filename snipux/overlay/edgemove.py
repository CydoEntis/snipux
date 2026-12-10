"""Moving the selection by dragging its edge.

Not built yet: every hook answers "not mine".
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, Qt

from snipux.overlay.part import OverlayPart


class EdgeMove(OverlayPart):
    @property
    def is_dragging(self) -> bool:
        return False

    def press(self, pos: QPointF) -> bool:
        """A left press, window-local, that no mark and no resize handle
        wanted, before the tool in hand sees it. True takes it."""
        return False

    def drag(self, pos: QPointF) -> None:
        """A move while `is_dragging`."""

    def release(self) -> None:
        """The drag ended, however it ended."""

    def cursor(self, pos: QPointF) -> Qt.CursorShape | None:
        return None
