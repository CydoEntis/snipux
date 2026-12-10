"""The overlay's keys, in the order they are considered.

Escape backs out one level at a time: a menu, the eyedropper, the selected
mark, and then the overlay. While a text label or a slider has the keyboard everything is suppressed except what
must not be: a focused child may never leave the user with no way out of
this full-screen window, nor with a broken undo stack, so Escape and
undo/redo are asked first.

Each step says whether it took the key; the first that does ends it.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QLineEdit, QSlider, QWidget

from snipux.overlay.part import OverlayPart
from snipux.overlay.reframing import NUDGE_KEY_DELTAS
from snipux.overlay.tools import STEP_KEYS

_CONTROL = Qt.KeyboardModifier.ControlModifier
_SHIFT = Qt.KeyboardModifier.ShiftModifier
_ALT = Qt.KeyboardModifier.AltModifier
_META = Qt.KeyboardModifier.MetaModifier


class Keyboard(OverlayPart):
    def suppressed(self) -> bool:
        """True while the keyboard is on a widget these shortcuts must leave alone:
        a slider, or a text field such as the text tool's. The style popup's
        own sliders never take focus, so that its keys work while it is open.

        The window's `focusWidget()`, not the application's: every such widget is
        inside it, and it answers whether or not the window was ever shown.
        """
        return isinstance(self._focused_child(), (QSlider, QLineEdit))

    def _focused_child(self) -> QWidget | None:
        """The child holding keyboard focus, counting a hidden one as none. With no
        button able to take focus (see `CloseButton`), a label the text tool
        hides has nowhere to hand it on to, and Qt leaves it named as the focus
        widget -- where it would swallow Escape and suppress every shortcut after
        the first label.
        """
        # `isHidden()`, not `not isVisible()`: a child of a window that was
        # never shown is not visible either, and the suppression tests give
        # a slider focus in exactly such a window.
        focus = self.window.focusWidget()
        return focus if focus is not None and not focus.isHidden() else None

    def _step_back(self) -> None:
        """Esc with nothing left to close: out of the overlay, bar two stages
        that are a level of their own."""
        window = self.window
        selected = window.selection.rect is not None and not window.recording.armed
        if selected and window.picking.window_armed:
            # Out of Window mode, back to choosing.
            window.set_selection(None)
            window.chooser.reopen()
            window.choosing.sync()
            window.apply_idle_cursor()
        elif selected and window.chooser.phase == "choosing":
            # The top bar reopened over a selection folds away first.
            window.chooser.collapse()
        else:
            window.cancel()

    def press(self, event: QKeyEvent) -> bool:
        if not self.window.session.accepts(replace_selection=True):
            return True
        if any(step(event) for step in (
            self._close_popup,
            self._cancel_dropper,
            self._cancel_unread,
            self._leave_pick,
            self._row_key,
            self._toggle_row,
            self._escape,
            self._undo_redo,
        )):
            return True
        if self.suppressed():
            return False
        if self.window.switching.key(event):
            return True
        if self.window.markpick.key(event) or self.window.recording.key(event):
            return True
        if any(step(event) for step in (self._nudge, self._enter, self._copy, self._finish)):
            return True
        # The tool and style letters are bare keys. A chord that happens to
        # end in one (Ctrl+X, Alt+R) is somebody else's shortcut, not a
        # request to switch tools.
        if event.modifiers() & (_CONTROL | _ALT | _META):
            return self._alt_gr_step(event)
        window = self.window
        return (
            window.bar.handle_tool_key(event.key())
            # 1-6, [ ] and D style the selected mark or the tool in hand,
            # whether the popup is open or not, and never close it.
            or window.tools.handle_key(event.key())
            or self._toggle_hints(event)
        )

    def _close_popup(self, event: QKeyEvent) -> bool:
        """Esc closes an open menu before it does anything else."""
        return event.key() == Qt.Key.Key_Escape and self.window.popups.close()

    def _cancel_dropper(self, event: QKeyEvent) -> bool:
        return event.key() == Qt.Key.Key_Escape and self.window.eyedropper.cancel()

    def _cancel_unread(self, event: QKeyEvent) -> bool:
        """Esc while Hide sensitive is still reading cancels the snip
        outright. Stepping back a stage, as Esc does otherwise, would leave
        a way to carry on with a selection nothing had checked.

        A selected mark or a label being typed is let go first, as ever.
        """
        window = self.window
        if (
            event.key() != Qt.Key.Key_Escape
            or not window.hiding.awaiting()
            or window.markpick.selected is not None
            or window.ink.text_editor.is_active()
        ):
            return False
        window.close()
        return True

    def _leave_pick(self, event: QKeyEvent) -> bool:
        """Ahead of the chooser, which reads a bare Escape as cancelling the
        snip."""
        window = self.window
        if event.key() != Qt.Key.Key_Escape:
            return False
        if window.picking.monitor_armed:
            window.picking.leave_monitor_mode()
        elif window.region_drag.is_active:
            window.region_drag.cancel()
        else:
            return False
        return True

    def _row_key(self, event: QKeyEvent) -> bool:
        """The chooser's letters, live whenever its row is on screen: with
        nothing selected, and again when it reopens over a selection. With
        the row collapsed they are the bar's tools.

        Not Escape over a selection, which folds the row and keeps the snip
        where the chooser reads it as cancelling.
        """
        chooser = self.window.chooser
        if self.window.selection.rect is not None and (
            chooser.phase != "choosing" or event.key() == Qt.Key.Key_Escape
        ):
            return False
        return not self.suppressed() and chooser.handle_key(
            event.key(), event.text(), event.modifiers()
        )

    def _toggle_row(self, event: QKeyEvent) -> bool:
        """Space stays the chooser's with a selection: it opens the row from
        its tab, and folds it back over the selection it left alone."""
        window = self.window
        if (
            event.key() != Qt.Key.Key_Space
            or window.selection.rect is None
            or window.picking.window_armed
            or window.recording.armed
            or self.suppressed()
        ):
            return False
        if window.chooser.phase == "collapsed":
            window.chooser.reopen()
        else:
            window.chooser.collapse()
        return True

    def _escape(self, event: QKeyEvent) -> bool:
        """Reached at all only when the focused child declined the key, which
        neither a QSlider nor a plain QLineEdit handles."""
        if event.key() != Qt.Key.Key_Escape:
            return False
        if isinstance(self._focused_child(), QLineEdit):
            # Only a callout's words get this far, and they are dropped: a
            # Text label finishes in its own field (`MarkPick`).
            self.window.ink.text_editor.abandon()
        elif not self.window.markpick.deselect():
            self._step_back()
        return True

    def _undo_redo(self, event: QKeyEvent) -> bool:
        """A label's own Ctrl+Z never gets here: QLineEdit takes it.

        Modifiers compared whole, not bitwise: Ctrl+Shift+Z's include
        Control, so an "is Control held" test would swallow every redo as an
        undo.
        """
        if event.key() != Qt.Key.Key_Z:
            return False
        if event.modifiers() == (_CONTROL | _SHIFT):
            self.window.ink.redo()
        elif event.modifiers() == _CONTROL:
            self.window.ink.undo()
        else:
            return False
        return True

    def _nudge(self, event: QKeyEvent) -> bool:
        """Only a selection somebody made, not a pick's live preview."""
        window = self.window
        if (
            event.key() not in NUDGE_KEY_DELTAS
            or window.selection.rect is None
            or window.picking.armed()
        ):
            return False
        window.reframing.nudge(event.key(), event.modifiers())
        return True

    def _enter(self, event: QKeyEvent) -> bool:
        """Enter fires the stage's primary action."""
        if event.key() not in (Qt.Key.Key_Enter, Qt.Key.Key_Return):
            return False
        window = self.window
        if window.recording.armed:
            # Which on a recording is Record, not Copy.
            window.recording.start()
        elif window.selection.rect is None or window.region_drag.is_active:
            # One still being dragged out commits on its own release; taken
            # here it was whatever the last move drew, down to nothing at
            # all -- and an empty crop came out as the whole screen.
            pass
        elif window.chooser.kind == "record":
            # Not armed: the recording was refused, or the region is one
            # this window recalled. Enter asks for the recording; it never
            # means a screenshot here.
            if not window.picking.take_hovered_window():
                window.commit_selection(window.selection.rect)
        else:
            window.delivery.finish_from_enter()
        return True

    def _copy(self, event: QKeyEvent) -> bool:
        """Ctrl+C, which Snipping Tool users press by habit. Taken whatever
        comes of it, or it falls through to C, the Callout letter.

        Nothing on the record side: a still of the region a recording is
        being set up around is the wrong capture, and the handoff gives the
        key no meaning there.
        """
        if event.key() != Qt.Key.Key_C or event.modifiers() != _CONTROL:
            return False
        if self._has_still():
            self.window.delivery.copy_from_key()
        return True

    def _finish(self, event: QKeyEvent) -> bool:
        """Ctrl+S saves and Ctrl+E opens Edit."""
        destination = {Qt.Key.Key_S: "Save", Qt.Key.Key_E: "Open"}.get(event.key())
        if destination is None or event.modifiers() != _CONTROL:
            return False
        if self._has_still():
            self.window.delivery.finish_as(destination)
        return True

    def _has_still(self) -> bool:
        window = self.window
        return (
            window.selection.rect is not None
            and not window.region_drag.is_active
            and not window.recording.armed
            and window.chooser.kind != "record"
        )

    def _alt_gr_step(self, event: QKeyEvent) -> bool:
        """AltGr, which Windows reports as Ctrl+Alt, is how [ and ] are typed
        at all on German and French layouts."""
        modifiers = event.modifiers()
        alt_gr = (
            modifiers & _CONTROL
            and modifiers & _ALT
            and event.text().isprintable()
            and event.text() != ""
        )
        return bool(
            alt_gr
            and event.key() in STEP_KEYS
            and self.window.tools.handle_key(event.key())
        )

    def _toggle_hints(self, event: QKeyEvent) -> bool:
        """`?`: hints are off by default, and this is the one place the whole
        shortcut list reads together."""
        if event.key() != Qt.Key.Key_Question:
            return False
        notices = self.window.notices
        notices.set_hints_enabled(not notices.hints_enabled)
        return True
