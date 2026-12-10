"""The platform seam: everything snipux needs from the OS beyond portable Qt.

SNX-85: snipux is going cross-platform (Windows to full parity, macOS
later), and almost none of it needs to know that -- overlay, shapes, marks,
review, settings and the chooser are all ordinary Qt and already behave
identically everywhere PySide6 runs. What actually differs by platform is
three things the app asks for at its edges:

  * installing/removing whatever makes an installed snipux launchable and
    discoverable outside a terminal (a desktop entry, an autostart entry, a
    global shortcut -- collectively "desktop integration")
  * (re)binding/unbinding that global shortcut on its own, independent of
    the rest of desktop integration -- what Settings does after a user
    changes it
  * where a saved image should go when the user hasn't chosen otherwise
  * (SNX-86) which `capture.CaptureBackend`s can even be tried here --
    `app.build_default_registry()` used to answer this itself by branching
    on `capture.detect_session_type()`, which has no answer at all on a
    platform with no notion of an X11/Wayland session type
  * (SNX-119) which `recording.RecordingBackend`s can even be tried here --
    the same seam as the line above, one operation later: nothing outside
    `platform/` should branch on `sys.platform` to pick a recorder either

`reserved_margins()` (and `reserved_top()`, its top edge) join
`ensure_stable_install()` as operations with a portable default rather than
required ones -- see their own docstrings.
`relaunch_without_console()` (#52) is another: only Windows has a console
that can take the tray app down with it.

That interface (`Platform`) is defined in `base/`, and this module is the one
place an implementation is picked -- from `sys.platform`, at import time, into
the module-level `current`. Nothing outside this package should
ever branch on `sys.platform`, or reach for gsettings, `.desktop` files, or
XDG paths directly, to get at any of this -- that is what makes this the one
seam to fill in for a new OS, rather than one of several call sites to find.

`linux/` and `windows/` are the real implementations. `darwin.py` is a stub:
every method raises `UnimplementedPlatformError`, naming both the platform
and the operation, rather than pretending to work -- so an unimplemented
platform fails loudly right here, at the seam, instead of leaving a
half-finished setup or a capture with no way to save it. Adding a real macOS
implementation later means filling `darwin.py` in against this interface;
nothing else should need to change.
"""

from __future__ import annotations

import sys

from .base import (
    CLICKED,
    ActionNotification,
    Platform,
    UnimplementedPlatformError,
    UpdateError,
)

__all__ = [
    "CLICKED",
    "ActionNotification",
    "Platform",
    "UnimplementedPlatformError",
    "UpdateError",
    "current",
    "is_linux",
    "is_windows",
    "os_name",
]


def is_windows() -> bool:
    """Whether this process is running on Windows.

    For the few places below the seam -- a backend's own `is_available()`,
    an error message -- that need the answer without a `Platform` object.
    Read live rather than cached, so a test that sets `sys.platform` sees
    its own value. Defined above `current` on purpose: `capture`,
    `recording` and `setup_desktop` import this package at their top,
    while `_select()` below imports modules that import them back, so these
    must already exist when that cycle re-enters this half-built module.
    """
    return sys.platform == "win32"


def is_linux() -> bool:
    """Whether this process is running on Linux. See `is_windows()`."""
    return sys.platform.startswith("linux")


def os_name() -> str:
    """The OS as a person would name it: `Linux`, `Windows`, `macOS`, or
    the raw `sys.platform` for anything else. See `is_windows()`."""
    if is_linux():
        return "Linux"
    return {"win32": "Windows", "darwin": "macOS"}.get(sys.platform, sys.platform)


def _select() -> Platform:
    """The one place `sys.platform` is read to choose an implementation --
    every other module reaches `current` instead.
    """
    if sys.platform.startswith("linux"):
        from . import linux

        return linux.LinuxPlatform()
    if sys.platform == "win32":
        from . import windows

        return windows.WindowsPlatform()
    if sys.platform == "darwin":
        from . import darwin

        return darwin.DarwinPlatform()
    raise RuntimeError(f"Snipux has no platform support for {sys.platform!r}")


# Selected once, at import time (the acceptance criterion this exists to
# satisfy), not lazily on first use -- so a platform with no implementation
# at all fails the moment snipux starts, not partway through whatever first
# happened to touch this module.
current: Platform = _select()
