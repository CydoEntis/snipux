"""Which mark on a canvas is selected, what can be done to it, and a drag of
it. All points are in the document's pixels."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen

from .. import markedit, shapes
from ..design import tokens
from ..marks import ToolStyle, snap_to_text

if TYPE_CHECKING:
    from .canvas import InkCanvas

# Screen pixels: how near a handle a press takes it, how far a press has to
# move to be a drag, and how wide a handle is.
_HANDLE_REACH_PX = 9.0
_DRAG_PX = 3.0
_HANDLE_PX = 8.0


class Selection:
    def __init__(self, canvas: InkCanvas):
        self._canvas = canvas
        # The mark, and where it was in the store: an undo puts another
        # object in its place.
        self.mark: shapes.Shape | None = None
        self._at = -1
        # A drag of it: what it is dragged by ("" for the whole mark), from
        # where, and the mark as it would be now.
        self._grip: tuple[str, QPointF] | None = None
        self.dragged: shapes.Shape | None = None

    def select(self, mark: shapes.Shape | None) -> None:
        self._grip = self.dragged = None
        if mark is not None:
            self._at = self._canvas.store.index_of(mark)
        changed = mark is not self.mark
        self.mark = mark
        self._canvas.update()
        if changed:
            self._canvas.selectionChanged.emit()

    def follow_store(self) -> None:
        """Stay on the mark through a change to the store."""
        mark = self.mark
        if mark is None:
            return
        marks = self._canvas.store.marks
        at = self._canvas.store.index_of(mark)
        if at >= 0:
            self._at = at
            return
        # Undone or redone into another of its own kind, or gone.
        then = marks[self._at:self._at + 1]
        same = then and type(then[0]) is type(mark)
        self.select(then[0] if same else None)

    # -- changing it -----------------------------------------------------

    def replace(self, new: shapes.Shape, *, merging: str = "") -> None:
        """Put `new` in the selected mark's place, and leave it selected."""
        old, self.mark = self.mark, new
        self._canvas.store.replace(old, new, merging=merging)
        self.select(new)
        self._canvas.marksChanged.emit()
        # The same mark to the user, but not what it was to whoever shows
        # its style.
        self._canvas.selectionChanged.emit()

    def delete(self) -> bool:
        mark = self.mark
        if mark is None:
            return False
        self.select(None)
        self._canvas.store.remove(mark)
        self._canvas.marksChanged.emit()
        return True

    def nudge(self, by: QPointF) -> bool:
        if self.mark is None:
            return False
        self.replace(markedit.moved(self.mark, by), merging="nudge")
        return True

    def restyle(self, style: ToolStyle) -> None:
        """Give the mark `style`, as its popover has it now."""
        old = self.mark
        was = markedit.style_of(old)
        new = markedit.styled(old, style)
        if isinstance(old, shapes.Highlighter) and style.snap != was.snap:
            new = replace(new, bands=[])
            if style.snap == "text":
                new = snap_to_text(new, self._canvas.document())
        if new == old:
            return
        # A slider's every step is not a step of its own to undo.
        slid = replace(was, size=style.size, strength=style.strength) == style
        self.replace(new, merging="size" if slid else "")

    # -- pointing at it --------------------------------------------------

    def _handle_at(self, position: QPointF) -> str | None:
        if self.mark is None or not self._canvas.showing(self.mark):
            return None
        near = {
            name: (point - position).manhattanLength()
            for name, point in markedit.handles(self.mark).items()
        }
        name = min(near, key=near.get, default=None)
        reach = self._canvas.from_screen(_HANDLE_REACH_PX)
        return name if name is not None and near[name] <= reach else None

    def mark_at(self, position: QPointF) -> shapes.Shape | None:
        canvas = self._canvas
        return canvas.store.mark_at(position, canvas.aim_slack, among=canvas.showing)

    def cursor_at(self, position: QPointF):
        """What a press here would take, as the pointer."""
        handle = self._handle_at(position)
        if handle is not None:
            return markedit.cursor(handle)
        if self.mark_at(position) is not None:
            return Qt.CursorShape.SizeAllCursor
        return Qt.CursorShape.ArrowCursor

    # -- dragging it -----------------------------------------------------

    def is_held(self) -> bool:
        return self._grip is not None

    def grab(self, position: QPointF) -> None:
        handle = self._handle_at(position)
        if handle is None:
            self.select(self.mark_at(position))
        if self.mark is not None:
            self._grip = (handle or "", position)

    def drag_to(self, position: QPointF) -> None:
        handle, pressed = self._grip
        by = position - pressed
        moved = by.manhattanLength() * self._canvas.scale()
        if self.dragged is None and moved < _DRAG_PX:
            return
        if handle:
            changed = markedit.resized(self.mark, handle, position)
        else:
            changed = markedit.moved(self.mark, by)
        # Never down to nothing: that is a mark nobody could find again.
        if shapes.finalize_mark(changed) is not None:
            self.dragged = changed
        self._canvas.update()

    def let_go(self) -> None:
        self._grip, changed, self.dragged = None, self.dragged, None
        if changed is not None:
            self.replace(changed)

    # -- painting --------------------------------------------------------

    def paint(self, painter: QPainter) -> None:
        """The outline and handles, in the canvas's pixels: the same size on
        screen at any zoom, and in no export."""
        canvas = self._canvas
        mark = self.dragged if self.dragged is not None else self.mark
        if mark is None or mark is canvas.labels.retyped:
            return
        painter.save()
        pen = QPen(QColor(tokens.Color.ACCENT))
        # Faint over a mark that is not in this frame, which is still the
        # one the buttons are for.
        if not canvas.showing(mark):
            pen.setStyle(Qt.PenStyle.DotLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        points = markedit.handles(mark)
        if set(points) != {"start", "end"}:
            box = markedit.bounds(mark)
            painter.drawRect(QRectF(
                canvas.to_widget(box.topLeft()), canvas.to_widget(box.bottomRight())
            ).adjusted(-4, -4, 4, 4))
        painter.setPen(QPen(QColor(tokens.Color.ACCENT_FG)))
        painter.setBrush(QColor(tokens.Color.ACCENT))
        half = _HANDLE_PX / 2
        for point in points.values():
            painter.drawEllipse(canvas.to_widget(point), half, half)
        painter.restore()
