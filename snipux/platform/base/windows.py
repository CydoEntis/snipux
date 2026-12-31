"""What an OS lets Snipux do with its own windows, and where they may go."""

from __future__ import annotations

from PySide6.QtCore import QMargins, QPoint, QRect, QSize


class WindowOperations:
    """Placing, focusing and showing windows. Every one has a portable
    default, and a platform overrides it only where Qt's answer is wrong."""

    def reserved_margins(self, screen) -> QMargins:
        """Logical pixels along each edge of `screen` that the desktop's own
        chrome owns -- a GNOME top bar, a dock, a Windows taskbar on any
        edge -- and will paint over an always-on-top window regardless of
        what that window thinks it covers.

        Chrome placement only. The capture still grabs the whole virtual
        desktop in one shot, per CLAUDE.md's one rule; this decides where
        the chooser, the floating bar and everything clamped alongside them
        may be *drawn*, which is an entirely different question from what is
        in the frame.

        Not one of the six required operations: `QScreen` answers it
        portably wherever the platform tells Qt the truth, so the default
        below is that portable answer and a platform overrides it only
        where Qt is wrong (`LinuxPlatform`, under X11). Empty margins are
        what a platform that cannot tell returns, and the cost of being
        wrong is chrome drawn where the shell covers it, never a capture
        that misses pixels.
        """
        geometry = screen.geometry()
        available = screen.availableGeometry()
        return QMargins(
            max(0, available.left() - geometry.left()),
            max(0, available.top() - geometry.top()),
            max(0, geometry.right() - available.right()),
            max(0, geometry.bottom() - available.bottom()),
        )

    def active_screen_geometry(self) -> QRect | None:
        """The screen the desktop considers active, when it can tell us.

        Qt normally exposes this through the global cursor position. Some
        Wayland compositors deliberately report a useless cursor position to
        clients, though, so their platform implementation may provide the
        compositor's own answer. ``None`` keeps the portable primary-screen
        fallback used everywhere else.
        """
        return None

    def reserved_top(self, screen) -> int:
        """The top edge of `reserved_margins`, for the callers that hang
        from it and need nothing else.
        """
        return self.reserved_margins(screen).top()

    def keep_others_maximised(self, widget) -> None:
        """Called each time a capture overlay, or the countdown that stands
        in for one, is about to be mapped, with its title already set.

        Chrome only. The overlay is a picture of the desktop, not a window
        on it, and a desktop that rearranges its windows whenever one opens
        -- un-maximising whatever had the workspace to itself -- does so
        for the overlay too, leaving the real desktop different from the
        picture of it. A platform where that happens puts the windows
        back. The default does nothing.
        """

    def take_keyboard_focus(self, widget) -> bool:
        """Make `widget` the window the keyboard is actually talking to, and
        say whether it worked. Called straight after `raise_()` and
        `activateWindow()`, on a widget that is already shown.

        Chrome only, but not cosmetic: every keyboard shortcut in the
        application depends on it. Qt's `activateWindow()` is a *request*,
        and on Windows it is one the system is allowed to refuse -- a
        process that does not own the foreground and did not receive the
        last input event cannot simply take it, which is the rule that stops
        background applications stealing your typing. Snipux runs into it
        from the front: it is woken by a global hotkey while another
        application is in front, puts a fullscreen window up, and that
        window is on top, visible, and not the one the keyboard is pointed
        at. Measured: with the overlay up, `GetForegroundWindow()` still
        returned the chat window behind it.

        True by default -- on Linux `activateWindow()` is honoured and there
        is nothing more to do, so the overlay's existing call already did
        the job and this reports it. A platform that needs more than that
        overrides this and says whether its own attempt worked.
        """
        return True

    def prepare_window(self, widget) -> None:
        """Called before an ordinary Snipux window -- Settings, the image
        editor, the player -- is shown, each time.

        Chrome only. These windows are frameless and draw their own title
        bar, and a desktop that decorates every window regardless puts a
        second one on top. The default does nothing, which is right
        wherever a frameless window is left alone.
        """

    def give_back_memory(self) -> None:
        """Called a moment after a window drawn by a page has closed, which
        frees tens of megabytes in small pieces. The default leaves them to
        the system's own allocator.
        """

    def toggle_maximised(self, widget) -> bool:
        """Maximise or restore `widget` where Qt's own `showMaximized()`
        is not listened to, and say whether this did it. False -- the
        default -- means the caller should ask Qt as usual.
        """
        return False

    def minimise(self, widget) -> bool:
        """`toggle_maximised`'s counterpart for the minimise button."""
        return False

    def maximised(self, widget) -> bool | None:
        """Whether `widget` is maximised, where Qt's own answer cannot be
        trusted; None -- the default -- where it can.
        """
        return None

    def prefetch_snip_state(self, screen_names: list[str], geometry_provider) -> None:
        """Ask the desktop, ahead of time, what the overlay will need to ask.

        Called on a worker thread at the start of a snip, so the answers are
        in hand by the time the screenshot comes back instead of being waited
        for one after another while the user watches. Nothing may be returned
        or raised: a platform that has nothing to ask does nothing, and one
        whose questions fail leaves the overlay to ask again itself.

        Qt objects are not touched here -- it runs off the GUI thread -- so
        the screens' names are passed in, already read.
        """

    def skip_map_animation(self, widget) -> bool:
        """Ask the desktop to show `widget` without its window-opening
        animation, and say whether it will. Called before `widget` is first
        shown, while its native window does not exist yet.

        Chrome only. The overlay is a frozen picture of the desktop, and a
        compositor that scales a newly mapped window into place makes that
        picture look like the screen zooming. Where this returns False the
        overlay maps itself transparent and reveals itself once the animation
        is over -- `OverlayWindow._REVEAL_DELAY_MS` on every snip, nearly half
        the time one took to appear. So True is worth that much, and must only
        be returned where the animation really is skipped.

        False by default: nothing is known to skip it on Windows or macOS,
        and neither has been measured.
        """
        return False

    def place_capture_overlay(self, widget, screen) -> bool:
        """Prepare ``widget`` to cover ``screen`` without real fullscreen.

        Called before the widget's native window exists. False keeps the
        portable Wayland fullscreen path; a compositor-specific platform may
        install a pre-map placement rule and return True.
        """
        return False

    def set_blur_behind(self, widget, blurred: bool) -> None:
        """Say whether what shows through `widget`, one `place_capture_overlay`
        placed, is to be blurred, where a compositor blurs it unasked."""

    def exclude_from_capture(self, widget) -> bool:
        """Ask the OS to leave `widget` out of screen captures while
        leaving it visible on screen. True if it took.

        Chrome only, like `reserved_top` and `records_audio`: it decides
        whether the recording bar and the region outline can be *trusted*
        not to film themselves, never what the recorder captures.

        Defaults to False -- "this platform cannot" -- because most cannot.
        Linux has no equivalent and this was introspected, not assumed:
        `org.gnome.Shell.Screencast`'s `ScreencastArea` takes `draw-cursor`
        and `framerate` and nothing else, and it captures the composited
        output, so a window on screen is a window in the file.

        **Callers must keep working when this returns False.** It is an
        improvement on top of correct placement, never a replacement for
        it: the bar still has to be positioned clear of the recorded area,
        because on every platform but one that is the only thing keeping it
        out of the recording.
        """
        return False

    def keep_on_top(self, widget) -> None:
        """Put an always-on-top `widget` back in front of other always-on-top
        windows -- a borderless full-screen game can be one -- without
        taking the keyboard. Called on each tick of a recording's bar.

        Does nothing by default: a window manager keeps its own stacking.
        """

    def shows_result_card(self) -> bool:
        """Whether the card that confirms a capture can be put in a corner of
        the screen without taking the keyboard. Where it cannot, a desktop
        notification says the same.

        Defaults to False.
        """
        return False

    def show_result_card(self, widget, rect: QRect) -> bool:
        """Show the result card at `rect` (logical, virtual-desktop), and say
        whether it could be."""
        widget.setGeometry(rect)
        widget.show()
        return True

    def places_windows(self) -> bool:
        """Whether a window of snipux's own lands where snipux puts it.

        Chrome only: it decides whether the recording chrome that has to
        sit clear of the recorded area -- the bar, the red outline, the
        countdown -- may be windows of their own. Where it is False they
        live inside the overlay while it is up, and are not shown once it
        closes, since a window the compositor placed could land inside the
        recording. Measured on GNOME 46 Wayland: the outline's four strips
        cascaded straight across the recorded region.

        Defaults to False; Windows and X11 answer True.
        """
        return False

    def place_recording_controls(
        self, widget, top_left: QPoint, size: QSize
    ) -> bool:
        """Place the live recording bar at ``top_left`` if this desktop can.

        This is narrower than :meth:`places_windows`: a Wayland compositor
        may expose a compositor-specific command for one small control window
        while still refusing ordinary client positioning.  The recording
        flow uses this only after its fullscreen selection surface has gone,
        never for overlays or monitor-sized windows.

        The portable answer is the ordinary Qt move on platforms which
        honour it.  Other platforms return False so the caller can remove a
        bar that might otherwise be placed inside the recording.
        """
        if not self.places_windows():
            return False
        widget.resize(size)
        widget.move(top_left)
        return True

    def show_recording_frame(self, widgets) -> bool:
        """Map the windows forming the live recording boundary.

        The widgets already carry their requested absolute geometries.  This
        operation is separate from :meth:`place_recording_controls` because
        four border strips can have duplicate sizes, so a compositor-specific
        implementation may need to map and identify them one at a time.
        """
        if not self.places_windows():
            return False
        for widget in widgets:
            widget.show()
        return True

    def uses_single_recording_frame_window(self) -> bool:
        """Whether the live boundary should use one transparent surface."""
        return False
