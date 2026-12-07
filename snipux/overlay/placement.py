"""Where the overlay's chrome may go, and on which monitor."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QCursor

from snipux import design
from snipux.overlay import monitors
from snipux.overlay.part import OverlayPart


class Placement(OverlayPart):
    # How much of the selection has to remain on the monitor its drag began
    # on for that monitor to keep the chrome. A third holds the case the
    # rule exists for, where the two monitors are near even, and lets go
    # when the selection has plainly moved next door.
    ANCHOR_MONITOR_SHARE = 1 / 3

    def __init__(self, window):
        super().__init__(window)
        # The last pointer position over the frozen desktop, window-local.
        # None until the first move.
        self.cursor_pos: QPointF | None = None
        # The monitor the row was last placed against by `follow_pointer`.
        self.chooser_monitor: QRectF | None = None

    def bounds(self) -> QRectF:
        """The rect every piece of floating chrome must stay inside,
        window-local: the usable area of `monitor`.

        Never the window's own rect. One window can span the whole virtual
        desktop, and monitors of different heights leave gaps inside that union
        which none of them displays.
        """
        return self.window.desk.to_local_rect(self.window.desk.usable_area(self.monitor()))

    def monitor(self) -> QRectF:
        """The monitor the chrome belongs on, absolute.

        The one the selection's drag started on, while it still holds a fair
        share of it: a drag carried a little past a bezel must not take the
        toolbar off the screen being worked on. Below that share, the monitor
        most of the selection is on -- a press that lands just the wrong side of
        a bezel would otherwise put the controls a screen away from every pixel
        being marked up. That is also the answer for a rect that came from no
        drag; its centre could be in a gap.

        With nothing selected, the monitor being worked on. Never the window's
        centre, which with one monitor above two others is the point all three
        share.
        """
        window = self.window
        if window.selection.rect is None:
            return self.active_monitor()
        desk = window.desk
        selection = QRectF(window.selection.rect)
        if self._keeps_the_chrome(self._started_on(), selection):
            return self._started_on()
        best, best_area = None, 0.0
        for geometry in desk.monitors:
            area = self._overlap(geometry, selection)
            if area > best_area:
                best, best_area = geometry, area
        if best is not None:
            return best
        return desk.monitor_at(desk.to_absolute(selection.center()))

    def _started_on(self) -> QRectF | None:
        window = self.window
        anchor = window.selection.anchor
        if anchor is None:
            return None
        return window.desk.monitor_containing(window.desk.to_absolute(anchor))

    def _keeps_the_chrome(self, monitor: QRectF | None, selection: QRectF) -> bool:
        if monitor is None:
            return False
        total = selection.width() * selection.height()
        return (
            total <= 0
            or self._overlap(monitor, selection) >= total * self.ANCHOR_MONITOR_SHARE
        )

    def _overlap(self, monitor: QRectF, selection: QRectF) -> float:
        overlap = self.window.desk.to_local_rect(monitor).intersected(selection)
        return overlap.width() * overlap.height()

    def bar_bounds(self) -> QRectF:
        """The rect the bar and everything hung off it must stay inside,
        window-local.

        `bounds`, unless a drag -- or a place remembered from one -- has put the
        bar on another monitor: a menu clamped into the selection's monitor would
        open across the gap between the two. Only what hangs off the bar follows
        it; the rest of the chrome belongs to the capture.
        """
        bounds = self.window.bar.current_bounds
        return QRectF(bounds) if bounds is not None else self.bounds()

    def bar_elsewhere(self) -> QRectF | None:
        """The usable area, window-local, of the monitor a drag can carry the
        bar to when the selection leaves it no room on its own. None when there
        is no other this window covers, or none that can hold the bar inside its
        margins.
        """
        window = self.window
        if window.selection.rect is None or len(window.desk.monitors) < 2:
            return None
        own = self.monitor()
        selection = window.desk.to_absolute_rect(QRectF(window.selection.rect))
        size = window.bar.sizeHint()
        margin = design.tokens.BarMetric.BAR_EDGE_MARGIN
        for other in monitors.other_screens_nearest_first(
            own, window.desk.covered_monitors(), selection
        ):
            usable = window.desk.usable_area(other)
            if (
                usable.width() >= size.width() + 2 * margin
                and usable.height() >= size.height() + 2 * margin
            ):
                return window.desk.to_local_rect(usable)
        return None

    def active_monitor(self) -> QRectF:
        """The monitor being worked on while nothing is selected, absolute, and
        the one answer to that: the row, the close button, a toast, the countdown
        and Full screen all take it, so none can land on another monitor.

        A tracked move is preferred over `QCursor.pos()`, the fallback for the
        moment the overlay opens. A pointer on no monitor this window covers gets
        the primary, and never a `QScreen`'s own geometry: chrome cannot be drawn
        where this window is not.
        """
        window = self.window
        if self.cursor_pos is not None:
            return window.desk.monitor_at(window.desk.to_absolute(self.cursor_pos))
        pointer = window.desk.monitor_containing(QPointF(QCursor.pos()))
        if pointer is not None:
            return pointer
        return monitors.interactive_geometry(window.desk.monitors)

    def follow_pointer(self) -> None:
        """Move the chooser row, and the close button with it, to the monitor
        the pointer is now on. Only while nothing is selected: after that the
        chrome stays where the capture is.

        Guarded on the monitor changing, because this runs on every mouse move.
        """
        window = self.window
        if self.cursor_pos is None or window.selection.rect is not None:
            return
        if not window.isVisible():
            return
        monitor = window.desk.monitor_at(window.desk.to_absolute(self.cursor_pos))
        if monitor == self.chooser_monitor:
            return
        self.chooser_monitor = monitor
        window.choosing.sync()
        # The close button answers the same question the row does
        # (`monitor`), so it crosses with it.
        window.notices.place_close_button()
