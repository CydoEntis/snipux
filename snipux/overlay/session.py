"""This window's place in a session of several: one per output, acting as one
(`group.OverlayGroup`). Alone, it is always the active one.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from snipux.capture import Frame
from snipux.overlay.part import OverlayPart

if TYPE_CHECKING:
    from snipux.overlay.window import OverlayWindow


class Session(OverlayPart):
    def __init__(
        self,
        window,
        *,
        gate: Callable[[OverlayWindow, bool], bool] | None,
        key_target: Callable[[], OverlayWindow] | None,
        on_hide: Callable[[OverlayWindow], None] | None,
        on_restore: Callable[[OverlayWindow, Frame | None], Frame | None] | None,
        on_dismissed: Callable[[], None] | None,
    ):
        super().__init__(window)
        # Asked before anything is done here. Entering another output adopts
        # the uncommitted state; a committed selection leaves every other
        # window inert.
        self._gate = gate
        self._key_target = key_target
        self._on_hide = on_hide
        self._on_restore = on_restore
        # Called once, as the window closes. In a group it closes every
        # other window, so Escape or a capture on any of them ends the snip.
        self.on_dismissed = on_dismissed
        self.active = True

    def key_target(self) -> OverlayWindow:
        """The window a key pressed here is for. With one per monitor, the
        one holding the keyboard is not always the one being worked on:
        hovering another moves the session there and leaves the keyboard
        behind, and P for the pen on one threw away the selection on the
        other."""
        return self.window if self._key_target is None else self._key_target()

    def dismissed(self) -> None:
        if self.on_dismissed is not None:
            self.on_dismissed()

    def hide_others(self) -> None:
        if self._on_hide is not None:
            self._on_hide(self.window)

    def restore_others(self, frame: Frame | None) -> Frame | None:
        """Bring the rest back after a delay, and get this window's part of
        `frame`."""
        if self._on_restore is None:
            return None
        return self._on_restore(self.window, frame)

    def accepts(self, *, replace_selection: bool = False) -> bool:
        """Whether this window may act: the group it is in decides."""
        return self._gate is None or self._gate(self.window, replace_selection)

    def set_active(self, active: bool) -> None:
        """Show chrome only on the window the session is on."""
        window = self.window
        self.active = bool(active)
        if not active:
            window.selection_painter.ants_timer.stop()
            window.menus.hide_all()
            window.notices.hide()
            window.chooser.hide_all()
            return
        if not window.isVisible():
            return
        window.selection_painter.ants_timer.start()
        window.bar_host.sync()
        window.notices.show()
        window.choosing.sync()

    def adopt(self, other: OverlayWindow) -> None:
        """Continue `other`'s uncommitted state on this output.

        Wayland cannot move one fullscreen surface across outputs. Each
        keeps its own, and the one under the pointer adopts the shared mode
        before it handles that pointer: no pixels are recaptured and no
        window is remapped.
        """
        window = self.window
        if window is other:
            return
        keeps_recalled = self._keeps_recalled(other)
        self._adopt_choices(other, keeps_recalled)
        self._adopt_picking(other)
        if not keeps_recalled:
            window.set_selection(None)
            window.chooser.reopen()
        window.choosing.sync()
        window.apply_idle_cursor()

    def _keeps_recalled(self, other: OverlayWindow) -> bool:
        """A rectangle this window recalled as it opened is the one thing
        here that is not `other`'s to replace: it is on this screen because
        the last snip was, and it used to vanish the moment the pointer
        arrived to use it. It gives way only to something the user has since
        armed on the other screen."""
        selection = self.window.selection
        return (
            selection.recalled
            and selection.rect is not None
            and other.chooser.kind == "stills"
            and not other.picking.armed()
        )

    def _adopt_choices(self, other: OverlayWindow, keeps_recalled: bool) -> None:
        window = self.window
        window.picking.mode = other.picking.mode
        window.delayed.delay = other.delayed.delay
        chooser = window.chooser
        chooser.set_kind(other.chooser.kind)
        chooser.set_after(other.chooser.after)
        chooser.set_delay(other.chooser.delay)
        if not keeps_recalled:
            chooser.set_mode(other.chooser.mode, announce=False)
        chooser.set_hide_sensitive(other.chooser.hide_sensitive)
        chooser.set_record_cursor(other.chooser.record_cursor)
        window.bar.set_capture_mode(other.picking.mode)
        window.menus.capture.set_delay(other.delayed.delay)
        # Last: a delay arriving on the chooser clears it.
        window.delayed.waited = other.delayed.waited

    def _adopt_picking(self, other: OverlayWindow) -> None:
        picking = self.window.picking
        picking.window_armed = other.picking.window_armed
        picking.monitor_armed = other.picking.monitor_armed
        picking.hovered_window = None
        picking.hovered_monitor = None
