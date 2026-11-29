"""Chrome placed by a selection, and dragged from there by its own surface."""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRect, QRectF, Qt, pyqtSignal

from snipux import setup_desktop

from . import placement
from .buttons import _Divider
from .chrome import BarChrome
from .placer import BarPlacer


class DraggableChrome(BarChrome):
    """The half of `FloatingBar` that is where it sits.

    The bar can be dragged by its own surface -- the padding round the row,
    the gaps between controls and the dividers, which is everywhere a press
    used to do nothing -- once `reposition` has placed it over a selection
    (#50, divergences.md 9). A press on a control is that control's, so a
    click can never turn into a drag. The review window lays its bar out
    itself and never calls `reposition`, so its bar does not drag: a drag
    has nothing to be clamped to until then.

    A selection that leaves the bar no room beside it keeps the bar on the
    selection's monitor, against its bottom margin (#79). On a desk with
    another monitor the host covers, a drag can carry it between the two
    (#50). `current_bounds` says which usable area it is in, so the host can
    keep what hangs off it there too.
    """

    # A drag of the bar itself crossed the drag threshold, and moved the
    # bar. What hangs off the bar is the host's, so it follows on these
    # rather than the bar reaching for it.
    dragStarted = pyqtSignal()
    dragMoved = pyqtSignal()
    # A drag ended somewhere the bar should go again the next time a
    # selection leaves it no room: which monitor, relative to the
    # selection's (`setup_desktop.BAR_ON_OWN_MONITOR` or
    # `BAR_ON_OTHER_MONITOR`), and the `spot` it ended on there, as (x, y).
    positionRemembered = pyqtSignal(str, float, float)

    spot = staticmethod(placement.spot)
    from_spot = staticmethod(placement.from_spot)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._placer = BarPlacer()

    @property
    def is_dragging(self) -> bool:
        """A press on the bar's own surface is open, whether or not it has
        moved far enough to be a drag yet.
        """
        return self._placer.is_held

    def set_remembered_position(self, position: setup_desktop.BarPosition | None) -> None:
        """Where the bar goes when a selection leaves it no room on either
        side -- which monitor, and the `spot` on it -- or None to leave that
        to `placement`.
        """
        self._placer.remembered = position

    @property
    def current_bounds(self) -> QRectF | None:
        """The usable area the bar is on now, in the parent's logical
        coordinates: the selection's own monitor's, or the other monitor's
        once a drag, or a place remembered from one, has put the bar there.
        None until `reposition` has placed it.

        What hangs off the bar is clamped into this. Clamped into the
        selection's monitor on behalf of a bar on the next one, a menu would
        open across the gap between the two, where nothing is drawn.
        """
        return self._placer.current_bounds

    def _is_grip(self, pos: QPointF) -> bool:
        """Whether a press at `pos` (this bar's own coordinates) takes hold
        of the bar rather than of a control.

        Asked of the widget under the press rather than left to which
        widget accepts it. A press reaches the bar whenever the widget under
        the pointer declines it, and a label or a plainly painted widget
        declines every press -- so a slot built from one would be a grip in
        the middle of the row. Only the bar's own surface and its dividers
        take hold of it, whatever the row comes to hold.
        """
        child = self.childAt(pos.toPoint())
        return child is None or isinstance(child, _Divider)

    def mousePressEvent(self, event) -> None:
        # Accepted whatever happens next, as every piece of chrome's press
        # is -- see `BarChrome`.
        event.accept()
        # A press while one is still open means its release was lost.
        self.end_drag()
        if (
            event.button() != Qt.MouseButton.LeftButton
            or not self._placer.is_placed
            or not self._is_grip(event.position())
        ):
            return
        self._placer.take_hold(self.mapToParent(event.position()), self.pos())

    def mouseMoveEvent(self, event) -> None:
        if not self._placer.is_held:
            return
        if not event.buttons() & Qt.MouseButton.LeftButton:
            self.end_drag()
            return
        pointer = self.mapToParent(event.position())
        if not self._placer.is_dragging:
            if not self._placer.starts_dragging(pointer):
                return
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.dragStarted.emit()
        self.move(self._placer.drag_to(pointer, self.size()))
        self.dragMoved.emit()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.end_drag()

    def end_drag(self) -> None:
        """End an open press on the bar, leaving the bar where its last move
        put it.

        A release is only one way that happens. The host calls this too for
        a move with no button held, a press elsewhere and the window losing
        focus -- the same guards `OverlayWindow._end_drags` keeps for a
        mark, so a lost release cannot leave the bar following the pointer.
        """
        dragged = self._placer.is_dragging
        remembered = self._placer.let_go(self.pos(), self.size())
        if dragged:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        if remembered is not None:
            self.positionRemembered.emit(remembered.monitor, *remembered.spot)

    # -- positioning -----------------------------------------------------

    def reposition(
        self, selection: QRect, bounds: QRectF, elsewhere: QRectF | None = None
    ) -> None:
        """Put the bar where it belongs for `selection`: where a drag put it
        for this same selection, and otherwise where `placement` says.

        `bounds` is the usable area of the selection's own monitor.
        `elsewhere` is the usable area of the monitor a drag can carry the
        bar to when the selection leaves it no room there, or None on a desk
        with no such monitor. All three are in the parent's logical
        coordinates.

        Kept apart from `placement` so the rule and applying it stay two
        things: a position the user chose replaces the one, not the other.
        """
        self._placer.set_placing(selection, bounds, elsewhere)
        # Placed over a selection, the bar has bounds a drag can be clamped
        # to, and its surface says it can be taken hold of. The controls
        # keep their own pointing hand.
        dragging = self._placer.is_dragging
        self.setCursor(
            Qt.CursorShape.ClosedHandCursor if dragging else Qt.CursorShape.OpenHandCursor
        )
        if dragging:
            # Mid-drag the pointer owns the bar's position.
            return
        size = self.sizeHint()
        self.setGeometry(QRect(self._placer.top_left(size), size))

    def place_again(self) -> bool:
        """Re-place the bar for what it was last placed for, at the size it
        is now. False when it never was."""
        last = self._placer.last_placing
        if last is not None:
            self.reposition(*last)
        return last is not None
