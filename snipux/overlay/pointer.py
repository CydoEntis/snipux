"""What the pointer does to the overlay: which of its parts a press, a move
or a release is for, in order.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QCursor, QMouseEvent

from snipux.overlay import eyedropper
from snipux.overlay.part import OverlayPart
from snipux.overlay.selectionframe import HANDLE_CURSORS, Handle


class Pointer(OverlayPart):
    def press(self, event: QMouseEvent) -> None:
        window = self.window
        if not window.session.accepts(replace_selection=True):
            return
        if event.button() == Qt.MouseButton.RightButton and window.region_drag.is_active:
            # Ahead of `end_drags`, which reads any press as a lost release
            # and commits the box as it stands -- with Instant, a right-click
            # meant to call the drag off captured it and closed instead.
            window.region_drag.cancel()
            return
        # A press while a drag is still open means that drag's release never
        # arrived. It ends here, as it stands, before this press can start
        # anything of its own.
        self.end_drags()
        if event.button() != Qt.MouseButton.LeftButton:
            return
        pos = event.position()
        window.popups.close()
        if self._dismisses_a_menu(pos):
            return
        self._step_the_row_aside()
        if not self._picks(pos):
            self._press_frame(pos)

    def double_click(self, event: QMouseEvent) -> None:
        """A second press, unless a mark has a use for it as a double."""
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self.window.session.accepts(replace_selection=True)
            and self.window.markpick.double_click(event.position())
        ):
            return
        self.press(event)

    def _dismisses_a_menu(self, pos: QPointF) -> bool:
        """A press outside an open menu closes it and does nothing more. A
        press *on* one never gets here -- see `BarChrome`."""
        window = self.window
        if window.menus.dismiss_capture(pos.toPoint()):
            window.menus.capture.hide()
            return True
        if not window.menus.close():
            return False
        # Unless a tool is armed and the press is inside the selection, where
        # it is the next mark. Swallowing that one read as the tool not
        # having been picked: choose a colour, drag, and nothing is drawn.
        return not (
            window.tools.in_hand()
            and window.selection.handle_at(pos) is None
            and self._works_on_selection(pos)
        )

    def _step_the_row_aside(self) -> None:
        """A press with the row reopened over a selection is getting back to
        work on it. It still does whatever it would have."""
        window = self.window
        if (
            window.selection.rect is not None
            and not window.picking.window_armed
            and window.chooser.phase == "choosing"
        ):
            window.chooser.collapse()

    def _picks(self, pos: QPointF) -> bool:
        """With a mode armed a press is always a pick, never a resize or a
        stroke."""
        picking = self.window.picking
        if picking.window_armed:
            picking.confirm_window(pos)
            return True
        if picking.monitor_armed:
            picking.confirm_monitor(pos)
            return True
        return False

    def _press_frame(self, pos: QPointF) -> None:
        window = self.window
        if window.markpick.press(pos):
            window.selection.recalled = False
            return
        handle = window.selection.handle_at(pos)
        if handle is not None:
            window.reframing.start(handle)
        elif window.edgemove.press(pos):
            return
        elif self._works_on_selection(pos):
            # Using a tool on a recalled rectangle is adopting it.
            window.selection.recalled = False
            self._use_tool(pos)
        else:
            window.region_drag.start(pos)

    def _use_tool(self, pos: QPointF) -> None:
        window = self.window
        if window.tools.eraser_active:
            # Armed for the whole press, so the eraser is swept across marks
            # rather than aimed at each one: the spec's "no drag" means it
            # draws nothing. A miss is a no-op inside erase_at.
            window.ink.erasing = True
            window.ink.erase_at(pos)
        elif window.eyedropper.active:
            # A click, not a drag: the tool stays armed, so several colours
            # can be taken in a row without a trip back to the bar.
            window.eyedropper.pick_at(pos)
        else:
            window.ink.start_stroke(pos)

    def _works_on_selection(self, pos: QPointF) -> bool:
        """Whether a press at `pos` (window-local logical), clear of every
        handle, is work on the selection rather than the start of a new one.

        A rectangle this window recalled by itself is worked on only with a
        tool armed, which is how it opens unless Settings arms none. It used
        to be reframed by every press until a tool was picked by hand, so
        Last region never opened ready to mark up. With no tool armed a press
        inside it can only mean another rectangle. Nor is it worked on
        from the record side, where there is nothing to draw on.

        One covering the whole monitor leaves no outside to press. Esc, or
        Region from the row, lets it go (`picking.dispatch`).
        """
        window = self.window
        if window.selection.rect is None or not QRectF(window.selection.rect).contains(pos):
            return False
        if not window.selection.recalled:
            return True
        return window.tools.in_hand() and window.chooser.kind != "record"

    def move(self, event: QMouseEvent) -> bool:
        """Whether the event goes on to `QWidget` as well."""
        window = self.window
        if not window.session.accepts():
            return False
        if self._dragging() and not event.buttons() & Qt.MouseButton.LeftButton:
            # Nothing is held, so the drag lost its release somewhere --
            # outside the window, to a grab, to anything. Without this,
            # ordinary movement would go on stretching the mark.
            self.end_drags()
        pos = event.position()
        # Followed whatever else is going on, so `picking` always knows
        # which display the cursor is on -- and ahead of the eraser, so its
        # sweep can fade the chrome it crosses.
        previous, window.placement.cursor_pos = window.placement.cursor_pos, pos
        if window.ink.erasing:
            window.ink.erase_at(pos)
            window.fade.sync()
            return False
        window.placement.follow_pointer()
        self._repaint_loupe(previous)
        if not self._hovers_a_pick(pos):
            constrain = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            if not self._drags_a_part(pos, constrain):
                self._work(pos, constrain)
            window.fade.sync()
        return True

    def _repaint_loupe(self, previous: QPointF | None) -> None:
        """Only where the loupe was and where it is now: nothing else
        repaints on a plain hover, and nothing else has changed."""
        window = self.window
        if window.eyedropper.active:
            window.update(
                window.eyedropper.region(previous)
                + window.eyedropper.region(window.placement.cursor_pos)
            )

    def _hovers_a_pick(self, pos: QPointF) -> bool:
        """Whether a pick or a region drag is in progress, which takes the
        move and leaves nothing of it to a resize or a stroke."""
        window = self.window
        if window.picking.window_armed:
            window.picking.preview_window(pos)
        elif window.picking.monitor_armed:
            window.picking.preview_monitor(pos)
        elif window.region_drag.is_active:
            window.region_drag.extend(pos)
        else:
            return False
        return True

    def _drags_a_part(self, pos: QPointF, constrain: bool) -> bool:
        """Whether a mark or the selection's edge is being dragged."""
        window = self.window
        if window.markpick.is_dragging:
            window.markpick.drag(pos, constrain)
        elif window.edgemove.is_dragging:
            window.edgemove.drag(pos)
        else:
            return False
        return True

    def _work(self, pos: QPointF, constrain: bool) -> None:
        window = self.window
        if window.ink.in_progress is not None:
            window.ink.extend_stroke(pos, constrain)
        handle = window.reframing.handle
        if handle is not None:
            window.reframing.resize(pos)
        else:
            handle = window.selection.handle_at(pos)
        self._show_cursor(pos, handle)

    def _show_cursor(self, pos: QPointF, handle: Handle | None) -> None:
        window = self.window
        selected = window.selection.rect
        shape = window.markpick.cursor(pos)
        if shape is None and handle is None:
            shape = window.edgemove.cursor(pos)
        if shape is not None:
            window.setCursor(shape)
        elif handle is not None:
            window.setCursor(HANDLE_CURSORS[handle])
        elif selected is not None and QRectF(selected).contains(pos):
            window.setCursor(_over_selection_cursor(window))
        else:
            window.apply_idle_cursor()

    def release(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            self.window.ink.erasing = False
            self.window.fade.sync()
            return
        self.end_drags(event.position())

    def _dragging(self) -> bool:
        window = self.window
        return (
            window.ink.in_progress is not None
            or window.ink.erasing
            or window.reframing.handle is not None
            or window.region_drag.is_active
            or window.markpick.is_dragging
            or window.edgemove.is_dragging
            or window.bar.is_dragging
        )

    def end_drags(self, pos: QPointF | None = None) -> None:
        """End whatever pointer drag is open: commit the mark being drawn,
        stop a sweep or a reframe, or confirm the region being dragged out.

        A release is only one way a drag ends. A release can be lost -- to a
        grab, to the pointer leaving the window, to focus going elsewhere --
        and a drag left open turns ordinary movement into stretching the
        mark until it covers the selection, which looks like a rendering
        fault and is not one. So this also runs for a move with no button
        held, for a press while a drag is still open, and for the window
        losing focus.

        Everything is read from the drag as it stands now, never from what
        it was when its press began: a mark keeps the end its last move gave
        it. `pos` is where a release landed, when there was one.

        A drag of the bar itself is one of these too. Its moves go to the
        bar while its button is held, but a move with no button held comes
        here -- the bar tracks no hover of its own -- as do a press on the
        frame and the window losing focus.
        """
        try:
            self._end_open_drags(pos)
        finally:
            self.window.fade.sync()

    def _end_open_drags(self, pos: QPointF | None) -> None:
        window = self.window
        window.bar.end_drag()
        window.ink.erasing = False
        window.markpick.release()
        moved = window.edgemove.is_dragging
        window.edgemove.release()
        if (window.reframing.stop() or moved) and window.selection.rect is not None:
            window.hiding.read_reframed()
        if window.region_drag.is_active:
            # Commits or discards, and never falls through to the stroke.
            window.region_drag.confirm(pos)
            return
        window.ink.end_stroke()


def _over_selection_cursor(window) -> QCursor | Qt.CursorShape:
    """A crosshair to draw, the eyedropper while it is armed, and a pointer
    for the eraser, which is clicked rather than dragged."""
    if window.eyedropper.active:
        return eyedropper.cursor()
    if window.tools.eraser_active:
        return Qt.CursorShape.PointingHandCursor
    return Qt.CursorShape.CrossCursor
