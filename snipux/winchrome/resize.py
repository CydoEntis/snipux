"""The resize borders a frameless window grows for itself."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QWidget

# How far in from an edge still counts as grabbing that edge. Matched to
# what a window manager gives its own borders -- much less and the window
# is not resizable in practice, much more and clicks near the edge of the
# content start missing what they were aimed at.
_RESIZE_MARGIN = 7

_LEFT, _RIGHT = Qt.Edge.LeftEdge, Qt.Edge.RightEdge
_TOP, _BOTTOM = Qt.Edge.TopEdge, Qt.Edge.BottomEdge

_RESIZE_CURSORS = {
    Qt.CursorShape.SizeHorCursor,
    Qt.CursorShape.SizeVerCursor,
    Qt.CursorShape.SizeFDiagCursor,
    Qt.CursorShape.SizeBDiagCursor,
}


def edges_at(window: QWidget, point: QPoint) -> Qt.Edge:
    """Which of `window`'s edges `point` (in its own coordinates) grabs."""
    edges = Qt.Edge(0)
    if point.x() <= _RESIZE_MARGIN:
        edges |= _LEFT
    elif point.x() >= window.width() - _RESIZE_MARGIN:
        edges |= _RIGHT
    if point.y() <= _RESIZE_MARGIN:
        edges |= _TOP
    elif point.y() >= window.height() - _RESIZE_MARGIN:
        edges |= _BOTTOM
    return edges


def cursor_for(edges: Qt.Edge) -> Qt.CursorShape:
    left, right = bool(edges & _LEFT), bool(edges & _RIGHT)
    top, bottom = bool(edges & _TOP), bool(edges & _BOTTOM)
    if (left and top) or (right and bottom):
        return Qt.CursorShape.SizeFDiagCursor
    if (right and top) or (left and bottom):
        return Qt.CursorShape.SizeBDiagCursor
    if left or right:
        return Qt.CursorShape.SizeHorCursor
    return Qt.CursorShape.SizeVerCursor


class EdgeResize:
    """A resize gesture, from the events of every widget in a window.

    It is handed the window each time rather than keeping it, so that what
    the window keeps does not keep the window.
    """

    def __init__(self):
        self._edges = Qt.Edge(0)
        # The window's geometry and the pointer at the press, both in
        # global coordinates, while a resize is ours to do.
        self._from: tuple[QRect, QPoint] | None = None

    def handle(self, window: QWidget, event: QMouseEvent) -> bool:
        """True when the event was a resize gesture and must go no further.

        Returning False for everything else matters as much as returning
        True here: these events are filtered on *every* descendant, so
        swallowing one that was not a resize would break every button in
        the window.
        """
        try:
            global_point = event.globalPosition().toPoint()
        except AttributeError:
            return False
        kind = event.type()
        if kind == QEvent.Type.MouseButtonRelease:
            return self._release(window)
        if kind == QEvent.Type.MouseMove:
            return self._move(window, global_point)
        if event.button() != Qt.MouseButton.LeftButton:
            return False
        return self._press(window, global_point)

    def _release(self, window: QWidget) -> bool:
        if self._from is None:
            return False
        self._from = None
        window.unsetCursor()
        return True

    def _move(self, window: QWidget, global_point: QPoint) -> bool:
        if self._from is not None:
            window.setGeometry(self._geometry_at(global_point, window.minimumSize()))
            return True
        edges = edges_at(window, window.mapFromGlobal(global_point))
        if edges:
            window.setCursor(cursor_for(edges))
            return True
        # Only ours to unset: a child that set its own cursor (the
        # rail's pointing hand, a text field's I-beam) must keep it.
        if window.cursor().shape() in _RESIZE_CURSORS:
            window.unsetCursor()
        return False

    def _press(self, window: QWidget, global_point: QPoint) -> bool:
        edges = edges_at(window, window.mapFromGlobal(global_point))
        if not edges:
            return False
        # Ask the compositor first. It knows about snapping, about screen
        # edges, and it is the only thing that can resize a window under
        # Wayland at all; the manual path below is the fallback, and the
        # one the offscreen platform in the tests uses.
        handle = window.windowHandle()
        if handle is not None and handle.startSystemResize(edges):
            return True
        self._edges = edges
        self._from = (window.geometry(), global_point)
        return True

    def _geometry_at(self, global_point: QPoint, minimum: QSize) -> QRect:
        """The manual fallback: work out the new geometry ourselves."""
        start_geometry, start_point = self._from
        delta = global_point - start_point
        rect = QRect(start_geometry)

        # `right`/`bottom` are the last pixel INSIDE the rect, so a width of
        # `w` spans left..left + w - 1. Without the -1 the window clamps to
        # one pixel over its own minimum, which is the kind of thing nobody
        # sees and every geometry test does.
        if self._edges & _LEFT:
            rect.setLeft(min(rect.left() + delta.x(), rect.right() - minimum.width() + 1))
        elif self._edges & _RIGHT:
            rect.setRight(max(rect.right() + delta.x(), rect.left() + minimum.width() - 1))
        if self._edges & _TOP:
            rect.setTop(min(rect.top() + delta.y(), rect.bottom() - minimum.height() + 1))
        elif self._edges & _BOTTOM:
            rect.setBottom(max(rect.bottom() + delta.y(), rect.top() + minimum.height() - 1))
        return rect
