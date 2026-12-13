"""Which display server this session runs on."""

from __future__ import annotations

import os


def detect_session_type() -> str:
    """Return 'wayland', 'x11', or 'unknown' based on XDG_SESSION_TYPE.

    Read at runtime, never assumed, per CLAUDE.md — the session type
    determines backend order and must reflect the environment the process
    is actually running in.
    """
    session_type = os.environ.get("XDG_SESSION_TYPE")
    if session_type == "wayland":
        return "wayland"
    if session_type == "x11":
        return "x11"
    return "unknown"


def on_kde_plasma() -> bool:
    """Whether the desktop is KDE Plasma, which has a screenshot service of
    its own. `setup_desktop.kde.is_kde_session` asks the same; this package
    cannot import that one without importing the platform seam mid-load."""
    desktops = os.environ.get("XDG_CURRENT_DESKTOP", "").lower().split(":")
    return "kde" in desktops or os.environ.get("KDE_FULL_SESSION", "").lower() == "true"
