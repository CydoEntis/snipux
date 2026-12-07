"""The overlay as a window on a desktop: its flags and geometry, and how it
gets on and off the screen without the compositor animating it."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QScreen

from snipux import platform
from snipux.capture import Frame
from snipux.overlay.part import OverlayPart


class Showing(OverlayPart):
    # How long to stay invisible while the compositor plays its map
    # animation. GNOME's is in this range; erring slightly long costs a few
    # imperceptible milliseconds, erring short lets the tail of the scale-up
    # show, which is the whole point of the exercise.
    _REVEAL_DELAY_MS = 220

    def __init__(self, window):
        super().__init__(window)
        # Deliberately NOT X11BypassWindowManagerHint, which would skip
        # Mutter's scale-up-on-map animation: measured, an override-redirect
        # window never becomes `_NET_ACTIVE_WINDOW`, and this one lives on
        # keyboard input.
        window.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        )
        # Asked before the native window exists, because a window type is
        # read when that is created. Where the platform can map this window
        # without the opening animation there is nothing to wait out.
        self.map_animation_skipped = platform.current.skip_map_animation(window)
        # Every pixel of this window is the frozen frame, so Qt must not
        # fill it with the palette's background first. That fill is what
        # flashed: one frame of flat colour before the first paintEvent,
        # read as the screen blinking before the snip.
        window.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        window.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self._place(window.desk.frame)
        self._pin(window.desk.frame)
        # For the handle cursors to update on a plain hover.
        window.setMouseTracking(True)

    def _place(self, frame: Frame) -> None:
        """Over the whole of `frame`, which already spans every monitor this
        window is for."""
        self.window.setGeometry(
            round(frame.logical_origin.x()),
            round(frame.logical_origin.y()),
            round(frame.logical_size.width()),
            round(frame.logical_size.height()),
        )

    def _pin(self, frame: Frame) -> None:
        """Or the window manager takes the geometry as a suggestion and
        shrinks this window to one monitor's work area: a 6400x1440 request
        came back from Mutter as 2560x1337+1920+32. The whole virtual
        desktop was then squeezed into that, and every coordinate dragged in
        it was scaled by the same factor.

        setFixedSize (min == max size hints), which leaves the window the
        manager's to give the keyboard to. Wayland is unaffected either way:
        a compositor sizes a fullscreen surface itself.
        """
        self.window.setFixedSize(
            round(frame.logical_size.width()), round(frame.logical_size.height())
        )

    def move_to(self, frame: Frame) -> None:
        """The pinned size first, or a desk that changed during a delay is
        squeezed into the old one by the geometry after it."""
        self._pin(frame)
        self._place(frame)

    def show_on(self, screen: QScreen | None) -> None:
        """Show the window; `screen` for a Wayland session, else None.

        Elsewhere a client's requested position is honoured, so a plain
        `show()` lands at the geometry set when it was built. On Wayland the
        compositor decides, and a plain shown window routinely lands away
        from the pixels its frame was captured from -- the desktop appearing
        twice, shifted. Fullscreen is the one state whose placement *is* the
        compositor's job, so that is asked for instead.
        """
        if screen is None:
            self._show_where_placed()
        else:
            self._show_filling(screen)
        # WindowStaysOnTopHint keeps it on top but doesn't itself force
        # keyboard focus, particularly right after a fullscreen state change.
        self._come_forward()

    def _show_where_placed(self) -> None:
        window = self.window
        if self.map_animation_skipped:
            # Nothing rendered beforehand: `grab()` paints into a pixmap of
            # its own, not this window's backing store, so the exposure
            # paints the whole frame again regardless. Measured on Windows,
            # the frozen screen appears about 8 ms sooner without it.
            window.show()
            return
        # Rendered once before mapping, so everything the first paint needs
        # is already built by the time the window is revealed.
        window.grab()
        self._hide_animation()
        window.show()
        QTimer.singleShot(self._REVEAL_DELAY_MS, self.reveal)

    def _show_filling(self, screen: QScreen) -> None:
        window = self.window
        placed_without_fullscreen = platform.current.place_capture_overlay(window, screen)
        # Forces the native window to exist: `windowHandle()` is None until
        # it does, and `setScreen` needs something to act on.
        window.winId()
        handle = window.windowHandle()
        if handle is not None:
            handle.setScreen(screen)
        if placed_without_fullscreen:
            window.show()
        elif self.map_animation_skipped:
            window.showFullScreen()
        else:
            self._hide_animation()
            window.showFullScreen()
            QTimer.singleShot(self._REVEAL_DELAY_MS, self.reveal)

    def _hide_animation(self) -> None:
        """Mapped transparent, then revealed. Mutter stages a newly mapped
        window by scaling it up into place, which over a frozen desktop
        reads as a page expanding across the area being captured: this has
        the compositor play it on something invisible."""
        self.window.setWindowOpacity(0.0)

    def reveal(self) -> None:
        """Full opacity, once the compositor has finished staging the map.

        Only if still visible: Esc, or a second request forwarded in, can
        close this window inside the delay, and reviving a closed overlay
        would be worse than the animation ever was.
        """
        if self.window.isVisible():
            self.window.setWindowOpacity(1.0)

    def before_close(self) -> None:
        """Transparent before the unmap, never after: Mutter stages that too,
        by scaling the window away, so it shrinks something already
        invisible.

        And synchronously, not by deferring the close a frame: `close()` is
        what tells `AppController` the session is over, and a shortcut
        pressed inside that gap would be refused as "already open".
        """
        if not self.map_animation_skipped:
            self.window.setWindowOpacity(0.0)

    def _come_forward(self) -> None:
        """Raised, and with the keyboard. `activateWindow()` is only a
        request, which Windows refuses a process that is not already in
        front -- and this one never is. The overlay then sat fullscreen on
        top of everything while every keystroke went to the window behind
        it. The seam takes the keyboard where a platform needs more than
        the request.
        """
        window = self.window
        window.raise_()
        window.activateWindow()
        platform.current.take_keyboard_focus(window)

    def show_again(self) -> None:
        """Back on screen after the delay, in front and with the keyboard:
        the countdown is for setting something up in another window, so that
        one has the foreground by now."""
        self.window.show()
        self._come_forward()
