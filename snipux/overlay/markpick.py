"""The mark that is selected on the overlay, and what is done to it there.

The style popup and the text bar both change it through `set_style`.
Pressing, dragging, keys and painting are not built yet: every hook answers
"not mine".
"""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QKeyEvent, QPainter

from snipux import markedit
from snipux.marks import ToolStyle
from snipux.overlay.part import OverlayPart
from snipux.shapes import Shape


class MarkPick(OverlayPart):
    # Another mark is selected or none is, or the selected one or a style
    # default changed through here.
    changed = Signal()

    def __init__(self, window):
        super().__init__(window)
        self._selected: Shape | None = None

    # -- what is selected ----------------------------------------------------

    @property
    def selected(self) -> Shape | None:
        """The selected mark, or None -- also once an undo has taken it."""
        mark = self._selected
        if mark is not None and self.window.ink.store.index_of(mark) < 0:
            return None
        return mark

    def select(self, mark: Shape | None) -> None:
        if mark is self._selected:
            return
        self._selected = mark
        self.window.update()
        self.changed.emit()

    def deselect(self) -> bool:
        """Let the selected mark go, and say whether there was one."""
        had = self.selected is not None
        self.select(None)
        return had

    # -- styling it ----------------------------------------------------------

    def style_tool(self) -> str | None:
        """The tool whose style is being shown: the selected mark's, else the
        one in hand."""
        mark = self.selected
        return markedit.tool_of(mark) if mark is not None else self.window.bar.active_tool

    def style(self) -> ToolStyle:
        """The selected mark's own style, else the default of the tool in
        hand."""
        mark = self.selected
        if mark is not None:
            return markedit.style_of(mark)
        return self.window.tools.styles.of(self.window.bar.active_tool)

    def set_style(self, *, merging: str = "", **changes) -> None:
        """Change `ToolStyle` fields on the selected mark, if there is one,
        and make them the tool's default.

        `merging` names a slider being dragged, so the whole drag is one undo
        step (`MarkStore.replace`).
        """
        tool = self.style_tool()
        if tool is None:
            return
        self.window.tools.styles.update(tool, **changes)
        mark = self.selected
        if mark is not None:
            changed = markedit.styled(mark, replace(markedit.style_of(mark), **changes))
            self._selected = changed
            self.window.ink.store.replace(mark, changed, merging=merging)
        self.changed.emit()

    # -- hooks the pointer, the keys and the painter call -----------------

    @property
    def is_dragging(self) -> bool:
        return False

    def press(self, pos: QPointF) -> bool:
        """A left press, window-local, before the selection's handles or the
        tool in hand see it. True takes it."""
        return False

    def drag(self, pos: QPointF, constrain: bool) -> None:
        """A move while `is_dragging`."""

    def release(self) -> None:
        """The drag ended, however it ended."""

    def double_click(self, pos: QPointF) -> bool:
        return False

    def cursor(self, pos: QPointF) -> Qt.CursorShape | None:
        """The pointer over `pos`, or None where nothing here is under it."""
        return None

    def key(self, event: QKeyEvent) -> bool:
        """A key no text field wanted. Escape never comes here: it is
        `deselect`, in its turn."""
        return False

    def paint(self, painter: QPainter) -> None:
        """The selected mark's frame and handles, over the ink."""
