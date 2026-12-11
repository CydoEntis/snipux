"""Moving the selection's frame: by a handle, or a pixel at a time by key.

Window-local logical throughout, so a step is one logical pixel at any
display scale and nothing here converts.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRect, QRectF, Qt

from snipux import design
from snipux.overlay.outline import follow
from snipux.overlay.part import OverlayPart
from snipux.overlay.selectionframe import (
    BOTTOM_HANDLES,
    LEFT_HANDLES,
    RIGHT_HANDLES,
    TOP_HANDLES,
    Handle,
)

NUDGE_KEY_DELTAS = {
    Qt.Key.Key_Left: (-1, 0),
    Qt.Key.Key_Right: (1, 0),
    Qt.Key.Key_Up: (0, -1),
    Qt.Key.Key_Down: (0, 1),
}
_NUDGE_STEP = 1
_NUDGE_STEP_SHIFT = 10


@dataclass
class _Edges:
    """Not a QRectF, which stores a size: moving one edge of that, and
    reading the other back, adds a rounding error the final round can see."""

    left: float
    top: float
    right: float
    bottom: float

    @classmethod
    def of(cls, rect: QRectF) -> _Edges:
        return cls(rect.left(), rect.top(), rect.right(), rect.bottom())


class Reframing(OverlayPart):
    # Keeps the selection clear of the hint HUD along the top.
    _TOP_CLEARANCE = 52

    def __init__(self, window):
        super().__init__(window)
        # The handle being dragged, and the selection as it stood when that
        # drag started: every edge the handle does not free is read from
        # there, never from the live selection, so the opposite one cannot
        # creep. None outside a drag.
        self.handle: Handle | None = None
        self.anchor: QRect | None = None

    def start(self, handle: Handle) -> None:
        # Dragging an edge is adopting the rectangle, recalled or not.
        self.window.selection.recalled = False
        self.handle = handle
        self.anchor = QRect(self.window.selection.rect)

    def stop(self) -> bool:
        """End the drag, and say whether there was one."""
        dragging = self.handle is not None
        self.handle = None
        self.anchor = None
        return dragging

    def _top_clearance(self) -> int:
        """Nothing to stay clear of while the HUD is off, which it is unless
        asked for: holding its strip shut would deny the selection room."""
        return self._TOP_CLEARANCE if self.window.notices.hints_enabled else 0

    def nudge(self, key: int, modifiers: Qt.KeyboardModifier) -> None:
        """One arrow press: move the selection by a pixel, or ten with Shift.

        Alt resizes from the bottom-right corner instead, as a single step
        of that corner's drag -- so it stops at the same minimum and the
        same edges as a real one.
        """
        shift = modifiers & Qt.KeyboardModifier.ShiftModifier
        step = _NUDGE_STEP_SHIFT if shift else _NUDGE_STEP
        dx, dy = NUDGE_KEY_DELTAS[key]
        if modifiers & Qt.KeyboardModifier.AltModifier:
            self._nudge_corner(dx * step, dy * step)
        else:
            self._nudge_whole(dx * step, dy * step)

    def _nudge_corner(self, dx: int, dy: int) -> None:
        self.anchor = QRect(self.window.selection.rect)
        self.handle = Handle.BOTTOM_RIGHT
        corner = QRectF(self.anchor).bottomRight()
        self.resize(corner + QPointF(dx, dy))
        self.stop()

    def _nudge_whole(self, dx: int, dy: int) -> None:
        """Within the edges `resize` keeps a drag to."""
        window = self.window
        rect = QRect(window.selection.rect)
        rect.translate(dx, dy)
        x = max(0, min(rect.x(), window.width() - rect.width()))
        y = max(self._top_clearance(), min(rect.y(), window.height() - rect.height()))
        rect.moveTo(x, y)
        window.set_selection(rect)

    def resize(self, pos: QPointF) -> None:
        """Apply one move of the handle's drag.

        Clamped in the order the README's "Re-framing" section gives --
        minimum size, `x >= 0`, clear of the hint HUD, inside the window --
        with two deliberate departures from it: the minimum is
        `tokens.Metric.SEL_MIN_W/H`, not the spec's 200x140, and nothing
        keeps room for the floating bar below. That once stopped the bottom
        edge 130px short of the screen, so a snip could not reach it; the
        bar moves inside or above instead (`FloatingBar._beside`).
        """
        edges = _Edges.of(QRectF(self.anchor))
        self._move_to_pointer(edges, pos)
        self._keep_inside(edges)
        selection = self.window.selection
        frame = QRect(
            round(edges.left),
            round(edges.top),
            round(edges.right - edges.left),
            round(edges.bottom - edges.top),
        )
        self.window.set_selection(frame, follow(selection.outline, selection.rect, frame))

    def _move_to_pointer(self, edges: _Edges, pos: QPointF) -> None:
        """The dragged edge stops a minimum size short of the one across
        from it, which never itself moves."""
        metric = design.tokens.Metric
        if self.handle in LEFT_HANDLES:
            edges.left = min(pos.x(), edges.right - metric.SEL_MIN_W)
        if self.handle in RIGHT_HANDLES:
            edges.right = max(pos.x(), edges.left + metric.SEL_MIN_W)
        if self.handle in TOP_HANDLES:
            edges.top = min(pos.y(), edges.bottom - metric.SEL_MIN_H)
        if self.handle in BOTTOM_HANDLES:
            edges.bottom = max(pos.y(), edges.top + metric.SEL_MIN_H)

    def _keep_inside(self, edges: _Edges) -> None:
        if self.handle in LEFT_HANDLES:
            edges.left = max(edges.left, 0.0)
        if self.handle in TOP_HANDLES:
            edges.top = max(edges.top, self._top_clearance())
        if self.handle in RIGHT_HANDLES:
            edges.right = min(edges.right, self.window.width())
        if self.handle in BOTTOM_HANDLES:
            edges.bottom = min(edges.bottom, self.window.height())
