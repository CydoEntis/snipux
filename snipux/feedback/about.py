"""What this computer is, as the feedback page asks it: what Snipux can
tell locally, from what the platform seam and the session already answer."""

from __future__ import annotations

import os
import platform as stdlib_platform

import PySide6
from PySide6.QtCore import qVersion

from snipux import __version__, capture, platform
from snipux.feedback import form
from snipux.updates.versions import shown

# Windows 11 still calls itself 10.0; its builds start here.
_FIRST_WINDOWS_11_BUILD = 22000


def this_computer() -> form.ThisComputer:
    return form.ThisComputer(
        version=shown(__version__), os=platform.os_name().lower(), system=system_line(),
    )


def system_line() -> str:
    """The detail a report needs, in one line: the OS by its own name, the
    desktop and session, Qt, and how Snipux was installed."""
    parts = [_os_line()]
    if platform.is_linux():
        parts.append(f"desktop: {_desktop() or 'unknown'}")
        parts.append(f"session: {capture.detect_session_type() or 'unknown'}")
    parts.append(f"Qt {qVersion()}, PySide6 {PySide6.__version__}")
    parts.append(f"build: {platform.current.build_kind()}")
    return ", ".join(parts)


def _desktop() -> str:
    return os.environ.get("XDG_CURRENT_DESKTOP", "")


def _os_line() -> str:
    if platform.is_windows():
        # The release Python reports can be 10 on Windows 11; the build cannot.
        release = "11" if _windows_build() >= _FIRST_WINDOWS_11_BUILD else "10"
        return f"Windows {release} ({stdlib_platform.version()})"
    # The distribution's own name ("Ubuntu 24.04.1 LTS") says more than a
    # kernel number. Elsewhere, release and build together.
    try:
        return f"{platform.os_name()} {stdlib_platform.freedesktop_os_release()['PRETTY_NAME']}"
    except (OSError, KeyError):
        return (
            f"{platform.os_name()} {stdlib_platform.release()} ({stdlib_platform.version()})"
        )


def _windows_build() -> int:
    """The build in "10.0.26100", or 0 when it does not read as one."""
    try:
        return int(stdlib_platform.version().split(".")[2])
    except (IndexError, ValueError):
        return 0
