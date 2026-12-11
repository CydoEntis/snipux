"""Choosing what to capture without dragging it: a window, a monitor, a
browser's page, the window the user was in.

Every one of them ends in `commit_selection`, as a drag does, so nothing
downstream needs to know how a selection was made. None of them came from a
drag, so none leaves the selection an anchor.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt

from snipux import design
from snipux.overlay.part import OverlayPart
from snipux.capture.geometry import GeometryProvider, UnsupportedGeometryProvider
from snipux.i18n import tr


class Picking(OverlayPart):
    def __init__(self, window, provider: GeometryProvider | None):
        super().__init__(window)
        self.provider = provider or UnsupportedGeometryProvider()
        self.mode: str = design.tokens.CAPTURE_MODES[0][0]
        # Window mode is armed until a click lands on a window. Its hover
        # preview is the selection; Full screen's never is.
        self.window_armed = False
        # (title, absolute rect) of the window under the pointer meanwhile.
        self.hovered_window: tuple[str, QRectF] | None = None
        # Full screen, on a desk with several monitors, until a click lands
        # on one; and the absolute rect of the one under the pointer.
        self.monitor_armed = False
        self.hovered_monitor: QRectF | None = None
        # Asked once, here: enumerating windows walks the whole desktop, and
        # the answer cannot change under a frozen frame.
        self.browser_tab = self.provider.browser_viewport()
        # Here because this window is not on screen yet. Once it is, snipux
        # is the focused window, and asking could only ever find that.
        self.active_window = self.provider.active_window()

    def window_name(self) -> str:
        """The title of the window the selection is of: the one under its
        middle, or the one the user was in where it takes in a whole monitor.
        Empty where this desktop cannot say."""
        rect = self.window.selection.rect
        if rect is None:
            return ""
        desk = self.window.desk
        taken = desk.to_absolute_rect(QRectF(rect))
        monitor = desk.monitor_containing(taken.center())
        if monitor is not None and taken.contains(monitor.adjusted(1, 1, -1, -1)):
            found = self.active_window
        else:
            found = self.provider.window_named_at(taken.center())
        return found[0] if found else ""

    def armed(self) -> bool:
        return self.window_armed or self.monitor_armed

    def disarm(self) -> None:
        self.window_armed = False
        self.monitor_armed = False
        self.hovered_monitor = None

    def ask_again_for_active_window(self) -> None:
        """After a delay, which exists so the screen can change. The opening
        answer is kept when nothing can be named this instant: the countdown
        was hidden a moment ago, and focus may not have settled back yet.
        """
        self.active_window = self.provider.active_window() or self.active_window

    def preview_window(self, pos: QPointF) -> None:
        """The window under `pos` (window-local), and none for a miss rather
        than the last one left stuck."""
        window = self.window
        desk = window.desk
        found = self.provider.window_named_at(desk.to_absolute(pos))
        self.hovered_window = found
        rect = None if found is None else found[1]
        window.set_selection(
            desk.to_local_rect(rect).toRect() if rect is not None else None
        )
        window.setCursor(Qt.CursorShape.CrossCursor)

    def preview_monitor(self, pos: QPointF) -> None:
        """Repainted only when the monitor changes, since this runs on every
        move. A gap between monitors highlights nothing."""
        window = self.window
        desk = window.desk
        monitor = desk.monitor_containing(desk.to_absolute(pos))
        if monitor != self.hovered_monitor:
            self.hovered_monitor = monitor
            window.update()
        window.setCursor(Qt.CursorShape.CrossCursor)

    def select_mode(self, mode: str) -> None:
        """A mode chosen, from the chooser or the bar's popover. With a delay
        set, acting on it waits for the fresh frame.
        """
        window = self.window
        self.disarm()
        window.update()
        # A switch mid-drag must not leave it open under the new mode.
        window.region_drag.anchor = None
        self._show_mode(mode)
        if window.delayed.delay != design.tokens.DELAYS[0]:
            window.delayed.start(mode)
            return
        self.dispatch(mode)

    def _show_mode(self, mode: str) -> None:
        """`announce=False`: the surfaces agreeing on one value, not a fresh
        choice, which would come straight back to `select_mode`."""
        self.mode = mode
        self.window.bar.set_capture_mode(mode)
        self.window.chooser.set_mode(mode, announce=False)

    def dispatch(self, mode: str) -> None:
        """Do what `mode` calls for, with no regard to the delay."""
        tokens = design.tokens
        begin = {
            tokens.CAPTURE_MODES[1][0]: self._enter_window_mode,
            tokens.CAPTURE_MODES[2][0]: self._begin_full_screen,
            tokens.BROWSER_MODE: self._select_browser_tab,
            tokens.ACTIVE_WINDOW_MODE: self._select_active_window,
            tokens.LAST_REGION_MODE: self.window.last_region.select,
            tokens.SCROLL_MODE: self.window.scrolling.begin,
            tokens.WEBCAM_MODE: self.window.webcam.begin,
        }.get(mode, self._begin_region)
        begin()
        self.window.apply_idle_cursor()

    def _begin_region(self) -> None:
        """Nothing to arm: the frame already takes a drag. But over the
        rectangle Last region opened on, the user wants another, and that
        one may leave nowhere to start it."""
        if self.window.selection.recalled:
            self.window.set_selection(None)

    def _begin_full_screen(self) -> None:
        # One monitor leaves nothing to choose; more leave which one -- the
        # line `Chooser._fires_immediately` draws too.
        if len(self.window.desk.monitors) > 1:
            self._enter_monitor_mode()
        else:
            self._select_full_screen()

    def _enter_window_mode(self) -> None:
        """Arm Window mode, or say it is not available here and fall back to
        Region on every surface showing the mode. A silent no-op would leave
        them reading "Window" for a mode that can never produce anything.
        """
        window = self.window
        if not self.provider.is_available():
            window.notices.say("window", tr("Window capture isn't available on this session"))
            self.fall_back_to_region()
            return
        self.window_armed = True
        # What was selected before is not a preview, and must not stand
        # until the first hover.
        window.set_selection(None)
        window.choosing.sync()

    def fall_back_to_region(self) -> None:
        fallback = design.tokens.CAPTURE_MODES[0][0]
        self._show_mode(fallback)
        self.window.menus.capture.set_mode(fallback)

    def confirm_window(self, pos: QPointF) -> None:
        """Take the window under `pos` (window-local). A miss leaves the mode
        armed: one mis-click does not end it.
        """
        window = self.window
        # No drag, so no anchor: the picked window's own rect is what
        # `placement.bounds` should resolve against.
        window.selection.anchor = None
        rect = self.provider.window_at(window.desk.to_absolute(pos))
        if rect is None:
            return
        self.window_armed = False
        self.hovered_window = None
        window.commit_selection(window.desk.to_local_rect(rect).toRect())

    def _select_full_screen(self) -> None:
        """The whole of the monitor being worked on, at once: there is one, or
        this window covers only one.
        """
        window = self.window
        # No drag, so no anchor: the picked display's own rect is what
        # `placement.bounds` should resolve against.
        window.selection.anchor = None
        rect = window.placement.active_monitor()
        window.commit_selection(window.desk.to_local_rect(rect).toRect())

    def take_hovered_window(self) -> bool:
        """Commit the window Window mode is previewing, as a click on it would, and
        say whether there was one.

        What a key has to do before it can act on the selection: the preview is
        the selection while picking, but nobody has chosen it, and everything a
        commit does -- Hide sensitive above all -- would be skipped.
        """
        window = self.window
        if not self.window_armed or window.selection.rect is None:
            return False
        rect = window.selection.rect
        self.window_armed = False
        self.hovered_window = None
        window.selection.anchor = None
        window.commit_selection(rect)
        return True

    def _enter_monitor_mode(self) -> None:
        """Arm Full screen on a desk with several monitors. The preview opens on
        the one being worked on, so something is highlighted before the pointer
        moves.
        """
        window = self.window
        self.monitor_armed = True
        window.set_selection(None)
        start = window.placement.active_monitor()
        self.hovered_monitor = start if start in window.desk.monitors else None
        window.choosing.sync()
        window.update()

    def confirm_monitor(self, pos: QPointF) -> None:
        """Take the monitor under `pos` (window-local). A press in a gap takes
        nothing and leaves the mode armed.
        """
        window = self.window
        monitor = window.desk.monitor_containing(window.desk.to_absolute(pos))
        if monitor is None:
            return
        self.monitor_armed = False
        self.hovered_monitor = None
        # No drag, so no anchor: the monitor's own rect is what
        # `placement.bounds` should resolve against.
        window.selection.anchor = None
        window.commit_selection(window.desk.to_local_rect(monitor).toRect())

    def leave_monitor_mode(self) -> None:
        """Back to the chooser, having captured nothing, rather than out of the
        snip: what is on screen is a highlight waiting for a click.
        """
        window = self.window
        self.monitor_armed = False
        self.hovered_monitor = None
        window.chooser.reopen()
        window.choosing.sync()
        window.apply_idle_cursor()
        window.update()

    def _select_browser_tab(self) -> None:
        """The page area of the frontmost browser, as found when the overlay opened:
        nothing can have moved under a frozen frame, and by now this window is in
        front of everything.
        """
        # No drag, so no anchor -- the page's own monitor is what
        # `placement.bounds` should resolve against, as for Window and Full
        # screen above.
        self.window.selection.anchor = None
        if self.browser_tab is None:
            return
        _title, viewport = self.browser_tab
        self._commit_found_rect(viewport)

    def _select_active_window(self) -> None:
        """The frame of the window the user was in, learned while this window was
        hidden: once it is up, it is the active window.
        """
        self.window.selection.anchor = None
        if self.active_window is None:
            return
        _title, rect = self.active_window
        self._commit_found_rect(rect)

    def _commit_found_rect(self, absolute: QRectF) -> None:
        """Commit an absolute rect a provider found, clipped to the frame -- never
        to one monitor, so a window straddling two comes out whole. One entirely
        off the frame commits nothing.
        """
        window = self.window
        usable = QRectF(absolute).intersected(
            window.desk.span
        )
        if usable.isEmpty():
            return
        window.commit_selection(window.desk.to_local_rect(usable).toRect())
