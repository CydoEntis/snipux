"""Moving the selection by dragging its edge; while a recording is armed,
by dragging inside it too, where there is nothing to draw.

Window-local logical throughout.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt

from snipux.overlay.outline import follow
from snipux.overlay.part import OverlayPart

# How far either side of the edge takes hold of it.
BAND = 6


class EdgeMove(OverlayPart):
    def __init__(self, window):
        super().__init__(window)
        # From the selection's top-left corner to the pointer. None outside a
        # drag.
        self._grip: QPointF | None = None

    @property
    def is_dragging(self) -> bool:
        return self._grip is not None

    def press(self, pos: QPointF) -> bool:
        """A left press, window-local, that no mark and no resize handle
        wanted, before the tool in hand sees it. True takes it."""
        if not self._grabs(pos):
            return False
        window = self.window
        # Moving a recalled rectangle is adopting it.
        window.selection.recalled = False
        self._grip = pos - QRectF(window.selection.rect).topLeft()
        window.setCursor(Qt.CursorShape.SizeAllCursor)
        return True

    def drag(self, pos: QPointF) -> None:
        """A move while `is_dragging`. The size never changes: the selection
        stops at the edge of what was photographed."""
        window = self.window
        rect = QRectF(window.selection.rect).toRect()
        corner = (pos - self._grip).toPoint()
        desk = window.desk.pictured
        rect.moveTo(
            max(0, min(corner.x(), desk.width() - rect.width())),
            max(0, min(corner.y(), desk.height() - rect.height())),
        )
        selection = window.selection
        window.set_selection(rect, follow(selection.outline, selection.rect, rect))

    def release(self) -> None:
        """The drag ended, however it ended."""
        self._grip = None

    def cursor(self, pos: QPointF) -> Qt.CursorShape | None:
        return Qt.CursorShape.SizeAllCursor if self._grabs(pos) else None

    def _grabs(self, pos: QPointF) -> bool:
        window = self.window
        if window.selection.rect is None or window.picking.armed():
            return False
        rect = QRectF(window.selection.rect)
        if not rect.adjusted(-BAND, -BAND, BAND, BAND).contains(pos):
            return False
        return window.recording.armed or not rect.adjusted(
            BAND, BAND, -BAND, -BAND
        ).contains(pos)
