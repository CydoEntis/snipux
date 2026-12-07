"""Where the bar is, and where a drag has taken it (#50)."""

from __future__ import annotations

import math

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize
from PySide6.QtWidgets import QApplication

from snipux import setup_desktop

from .placement import beside, clamped, placement, resolve, spot


class BarPlacer:
    """What the bar remembers of its own position: the selection and usable
    areas it was last placed for, the press on it that may become a drag, and
    where a drag left it.

    Every point and rect is in the bar's parent's logical coordinates, which
    the bar's own are not: those move with the bar, so a drag measured in them
    would chase itself.
    """

    def __init__(self) -> None:
        # The last placing, or None until the first: what lets the bar be
        # placed again when its own width changes.
        self._selection: QRect | None = None
        self._bounds: QRectF | None = None
        # The usable area of the monitor a drag can carry the bar to when
        # the selection leaves it no room on its own (#50), or None on a desk
        # with no such monitor -- and which of the two the bar is on now.
        self._elsewhere: QRectF | None = None
        self._monitor = setup_desktop.BAR_ON_OWN_MONITOR
        # A press on the bar's own surface that may become a drag: where it
        # landed and where the bar's top-left was then. None while no press
        # is open.
        self._press: QPointF | None = None
        self._origin: QPoint | None = None
        self._dragging = False
        # Where a drag put the bar for the selection it was made over --
        # which monitor, and the `spot` on it -- kept until that selection
        # changes, so a re-sync for the same selection does not snap the
        # bar back.
        self._dragged: setup_desktop.BarPosition | None = None
        self._dragged_for: QRect | None = None
        # Where the bar goes when neither side of a selection has room, or
        # None for the automatic answer.
        self.remembered: setup_desktop.BarPosition | None = None

    # -- where it is -----------------------------------------------------

    @property
    def is_placed(self) -> bool:
        return self._bounds is not None

    @property
    def last_placing(self) -> tuple[QRect, QRectF, QRectF | None] | None:
        """The arguments `set_placing` had last."""
        if self._selection is None or self._bounds is None:
            return None
        return self._selection, self._bounds, self._elsewhere

    @property
    def current_bounds(self) -> QRectF | None:
        return self._bounds_on(self._monitor)

    def _bounds_on(self, monitor: str) -> QRectF | None:
        if monitor == setup_desktop.BAR_ON_OTHER_MONITOR and self._elsewhere is not None:
            return self._elsewhere
        return self._bounds

    def set_placing(
        self, selection: QRect, bounds: QRectF, elsewhere: QRectF | None
    ) -> None:
        """Say what the bar is being placed for, before asking `top_left`."""
        if self._dragged_for is not None and QRect(selection) != self._dragged_for:
            self._dragged = None
            self._dragged_for = None
        self._selection = selection
        self._bounds = bounds
        self._elsewhere = elsewhere

    def top_left(self, size: QSize) -> QPoint:
        """Where a bar of `size` goes: where a drag put it for this same
        selection, and otherwise where `placement` says."""
        if self._dragged is not None:
            self._monitor, top_left = resolve(
                self._dragged, self._bounds, self._elsewhere, size
            )
        else:
            self._monitor, top_left = placement(
                QRectF(self._selection), self._bounds, size, self.remembered, self._elsewhere
            )
        return top_left

    # -- dragging --------------------------------------------------------

    @property
    def is_held(self) -> bool:
        """A press on the bar's own surface is open, whether or not it has
        moved far enough to be a drag yet."""
        return self._press is not None

    @property
    def is_dragging(self) -> bool:
        return self._dragging

    def take_hold(self, pointer: QPointF, top_left: QPoint) -> None:
        self._press = pointer
        self._origin = top_left

    def starts_dragging(self, pointer: QPointF) -> bool:
        """Whether the open press becomes a drag at `pointer`. A press on the
        padding is usually a click that missed a button by a pixel or two,
        and must leave the bar where it is."""
        if (pointer - self._press).manhattanLength() < QApplication.startDragDistance():
            return False
        self._dragging = True
        return True

    def drag_to(self, pointer: QPointF, size: QSize) -> QPoint:
        """Where the drag puts a bar of `size`.

        The pointer picks the monitor and the bar is clamped inside it, so
        carrying it over a bezel moves it across in one step rather than
        letting it hang half over the gap.
        """
        self._monitor = self._monitor_under(pointer, size)
        travel = pointer - self._press
        return clamped(QPointF(self._origin) + travel, self.current_bounds, size)

    def let_go(self, top_left: QPoint, size: QSize) -> setup_desktop.BarPosition | None:
        """Close the press on a bar of `size` at `top_left`, and say what it
        left to remember, if anything.

        A drag made while the selection has no room beside it is remembered:
        from then on it is the answer whenever a selection leaves no room,
        over the placement at the foot of the selection's monitor, so the two
        never take turns. One made beside a selection with room is kept for
        that selection only: it moved the bar for this snip, and remembering
        it would change where the bar goes for a whole-monitor snip that it
        was never about.
        """
        dragged = self._dragging
        self._press = None
        self._origin = None
        self._dragging = False
        if not dragged or self.last_placing is None:
            return None
        monitor = (
            self._monitor if self._elsewhere is not None else setup_desktop.BAR_ON_OWN_MONITOR
        )
        position = setup_desktop.BarPosition(
            monitor, spot(QPointF(top_left), self._bounds_on(monitor), size)
        )
        self._dragged = position
        self._dragged_for = QRect(self._selection)
        if self._has_room(size):
            return None
        self.remembered = position
        return position

    def _has_room(self, size: QSize) -> bool:
        """Whether the selection leaves a bar of this size room beside it on
        its own monitor."""
        return beside(QRectF(self._selection), self._bounds, size) is not None

    def _monitor_under(self, pointer: QPointF, size: QSize) -> str:
        """Which monitor a drag with the pointer at `pointer` puts the bar
        on: the one whose usable area is nearest the pointer, or the one it
        is already on when both are as near.

        Nearest, not "the one under the pointer": the pointer can be on
        neither, in the gap beside a staggered monitor, over a dock, or on a
        third monitor the bar is never sent to. The bar is then clamped into
        whichever usable area is closest, so it is never drawn where no
        monitor shows it.

        The other monitor is a choice only while the selection leaves no
        room on its own. Beside a selection with room a drag moves the bar
        for that snip alone, and taking it to another monitor would send it
        away from a selection it can sit beside.
        """
        own = setup_desktop.BAR_ON_OWN_MONITOR
        if self._elsewhere is None or self._has_room(size):
            return own
        to_own = _distance(self._bounds, pointer)
        to_other = _distance(self._elsewhere, pointer)
        if to_own == to_other:
            return self._monitor
        return own if to_own < to_other else setup_desktop.BAR_ON_OTHER_MONITOR


def _distance(bounds: QRectF, pointer: QPointF) -> float:
    """How far `pointer` is outside `bounds`, 0 inside it."""
    across = max(bounds.left() - pointer.x(), 0.0, pointer.x() - bounds.right())
    down = max(bounds.top() - pointer.y(), 0.0, pointer.y() - bounds.bottom())
    return math.hypot(across, down)
