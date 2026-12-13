"""Grabbing the virtual desktop, once, as a `Frame`.

`registry.py` tries a platform's backends in order, one file each; which
ones a platform has is decided by the builders in `builders.py`. `geometry/`
says where the windows on that desktop are.

Imported by the platform seam while this package is still loading (see
docs/ARCHITECTURE.md, "Rules that are easy to break"): it may take this
package as a module, and reach into it only when called.
"""

from .builders import build_linux_registry, build_windows_registry
from .frame import Frame
from .geometry import (
    GeometryProvider,
    HyprlandWindowGeometryProvider,
    KWinWindowGeometryProvider,
    UnsupportedGeometryProvider,
    WindowsWindowGeometryProvider,
    X11WindowGeometryProvider,
    XwininfoWindowGeometryProvider,
)
from .registry import (
    BackendRegistry,
    CaptureBackend,
    CaptureError,
    UnsupportedPlatformBackend,
)
from .session import detect_session_type

__all__ = [
    "BackendRegistry",
    "CaptureBackend",
    "CaptureError",
    "Frame",
    "GeometryProvider",
    "HyprlandWindowGeometryProvider",
    "KWinWindowGeometryProvider",
    "UnsupportedGeometryProvider",
    "UnsupportedPlatformBackend",
    "WindowsWindowGeometryProvider",
    "X11WindowGeometryProvider",
    "XwininfoWindowGeometryProvider",
    "build_linux_registry",
    "build_windows_registry",
    "detect_session_type",
]
