"""Capturing through Qt's own `QScreen.grabWindow`, on X11 and on Windows."""

from __future__ import annotations

from PySide6.QtCore import QRectF

from snipux import platform

from . import screens
from .composite import frame_from_screen_images, grab_all_screens
from .frame import Frame
from .registry import CaptureBackend
from .session import detect_session_type


class QtNativeX11Backend(CaptureBackend):
    """Captures via Qt's own `QScreen.grabWindow` — no process spawn.

    Registered first: it costs nothing to check and spawns nothing to run,
    so it's preferred over shelling out whenever it's usable.
    """

    def name(self) -> str:
        return "qt-native"

    def is_available(self) -> bool:
        return detect_session_type() == "x11"

    def unavailable_reason(self) -> str | None:
        return None if self.is_available() else "not an X11 session"

    def is_unnoticed(self) -> bool:
        return True

    def capture(self) -> Frame:
        # One session-wide ratio, taken from the primary screen, rather
        # than each screen's own devicePixelRatio() — Frame/crop() can only
        # represent a single scale factor for the whole image, so
        # compositing per-screen ratios would get the canvas size right
        # while silently misplacing/missizing whichever monitor doesn't
        # match. GNOME/X11 scaling is session-wide in practice anyway; true
        # per-monitor DPI on X11 would need a Frame-level model change,
        # which is out of scope here.
        ratio = screens.primary_ratio()
        return grab_all_screens(ratio)


class QtNativeWindowsBackend(CaptureBackend):
    """Captures via Qt's own `QScreen.grabWindow`, composited across every
    screen by `grab_all_screens` -- the same routine
    `QtNativeX11Backend` uses.

    Unlike Wayland, where a client cannot read the screen directly and
    `grabWindow` comes back black, Windows lets Qt read real pixels this
    way -- confirmed on an actual three-monitor Windows desktop (one
    screen to the right of the primary, one above-and-left of it, i.e. a
    virtual desktop with both a negative x and a negative y origin): every
    monitor came back with its own real, distinct content, not a black
    image and not three copies of the primary. Registered first, same
    reasoning as `QtNativeX11Backend`: free to check, nothing to spawn.
    """

    def name(self) -> str:
        return "qt-native"

    def is_available(self) -> bool:
        return platform.is_windows()

    def unavailable_reason(self) -> str | None:
        return None if self.is_available() else "not running on Windows"

    def is_unnoticed(self) -> bool:
        return True

    def capture(self) -> Frame:
        if screens.differ_in_scale():
            return self._capture_mixed_scale()
        ratio = screens.primary_ratio()
        return grab_all_screens(ratio)

    def _capture_mixed_scale(self) -> Frame:
        """Each screen's `grabWindow(0)` kept at its own native size, for
        `frame_from_screen_images` -- compositing them at the primary's one
        ratio, as the uniform path does, resampled every other screen and
        put it at the wrong place in the image."""
        shots = []
        for screen in screens.all_screens():
            pixmap = screen.grabWindow(0)
            if pixmap.isNull():
                raise RuntimeError("qt-native: grabWindow returned an empty image for a screen")
            shots.append((QRectF(screen.geometry()), pixmap.toImage()))
        return frame_from_screen_images(shots)
