"""Where the windows on screen are, one provider per session type."""

from .hyprland import HyprlandWindowGeometryProvider
from .kwin import KWinWindowGeometryProvider
from .provider import GeometryProvider, UnsupportedGeometryProvider
from .windows import WindowsWindowGeometryProvider
from .wmctrl import X11WindowGeometryProvider
from .xwininfo import XwininfoWindowGeometryProvider

__all__ = [
    "GeometryProvider",
    "HyprlandWindowGeometryProvider",
    "KWinWindowGeometryProvider",
    "UnsupportedGeometryProvider",
    "WindowsWindowGeometryProvider",
    "X11WindowGeometryProvider",
    "XwininfoWindowGeometryProvider",
]
