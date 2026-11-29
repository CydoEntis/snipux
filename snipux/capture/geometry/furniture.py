"""The X11 windows nobody means to capture."""

from __future__ import annotations

# EWMH window types that are furniture rather than something anyone
# meant to capture. The desktop is the one that matters here: GNOME's
# is a real managed window, one per monitor, covering its whole monitor
# *including* the shell bar -- so hovering empty desktop offered "the
# entire monitor, top bar included" as a window to record.
FURNITURE_TYPES = ("_NET_WM_WINDOW_TYPE_DESKTOP", "_NET_WM_WINDOW_TYPE_DOCK")


def is_furniture(window_type: str) -> bool:
    """Whether a `_NET_WM_WINDOW_TYPE` value names a desktop or a dock."""
    return any(kind in window_type for kind in FURNITURE_TYPES)
