"""Moving and resizing a frameless window when the page is what was grabbed."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

_EDGES = {
    "top": Qt.Edge.TopEdge, "bottom": Qt.Edge.BottomEdge,
    "left": Qt.Edge.LeftEdge, "right": Qt.Edge.RightEdge,
}


def move_window(window: QWidget) -> None:
    handle = window.windowHandle()
    if handle is not None:
        handle.startSystemMove()


def resize_window(window: QWidget, edges: list[str]) -> None:
    handle = window.windowHandle()
    if handle is None or window.isMaximized():
        return
    grabbed = Qt.Edge(0)
    for edge in edges:
        grabbed |= _EDGES[edge]
    handle.startSystemResize(grabbed)
