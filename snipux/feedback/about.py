"""What this computer is, as the bug form asks it: what Snipux can tell
locally, from what the platform seam and the session already answer."""

from __future__ import annotations

import os
import platform as stdlib_platform
import sys

import PySide6
from PySide6.QtCore import qVersion

from snipux import __version__, capture, platform, setup_desktop
from snipux.feedback import form
from snipux.updates.versions import shown

# Windows 11 still calls itself 10.0; its builds start here.
_FIRST_WINDOWS_11_BUILD = 22000


def this_computer() -> form.ThisComputer:
    return form.ThisComputer(
        version=shown(__version__), os=os_choice(),
        session=session_choice(), system=system_line(),
    )


def os_choice() -> str:
    """The form's OS and desktop choice for this computer, or empty."""
    if platform.is_windows():
        return form.WINDOWS_11 if _windows_build() >= _FIRST_WINDOWS_11_BUILD else form.WINDOWS_10
    if not platform.is_linux():
        return ""
    if setup_desktop.is_kde_session():
        return form.KDE_PLASMA
    if setup_desktop.is_hyprland_session():
        return form.HYPRLAND
    if "gnome" in _desktop().lower():
        return form.GNOME
    return form.OTHER_LINUX


def session_choice() -> str:
    if not platform.is_linux():
        return form.NO_SESSION
    return {"wayland": form.WAYLAND, "x11": form.X11}.get(capture.detect_session_type(), "")


def system_line() -> str:
    """The detail the choices leave out, in one line: the OS by its own
    name, the desktop, Qt, and how Snipux was installed."""
    parts = [f"{platform.os_name()} {_os_version()}"]
    if platform.is_linux():
        parts.append(f"desktop: {_desktop() or 'unknown'}")
    parts.append(f"Qt {qVersion()}, PySide6 {PySide6.__version__}")
    # A PyInstaller bundle (the Windows exe, the AppImage) sets `frozen`;
    # nothing tells pip, pipx and a source checkout apart, so they share one
    # answer rather than a guess.
    parts.append("bundled build" if getattr(sys, "frozen", False) else "Python package")
    return ", ".join(parts)


def _desktop() -> str:
    return os.environ.get("XDG_CURRENT_DESKTOP", "")


def _os_version() -> str:
    # The distribution's own name ("Ubuntu 24.04.1 LTS") says more than a
    # kernel number. Elsewhere, release and build together.
    try:
        return stdlib_platform.freedesktop_os_release()["PRETTY_NAME"]
    except (OSError, KeyError):
        return f"{stdlib_platform.release()} ({stdlib_platform.version()})"


def _windows_build() -> int:
    """The build in "10.0.26100", or 0 when it does not read as one."""
    try:
        return int(stdlib_platform.version().split(".")[2])
    except (IndexError, ValueError):
        return 0
