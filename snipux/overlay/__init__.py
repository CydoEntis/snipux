"""The frozen-frame overlay, where a snip is selected, re-framed and
annotated in place. `window.OverlayWindow` is the place to start reading."""

from snipux.overlay.monitors import other_screens_nearest_first
from snipux.overlay.opening import open_overlay
from snipux.overlay.providers import GeometryProvider, UnsupportedGeometryProvider
from snipux.overlay.window import OverlayWindow

__all__ = [
    "GeometryProvider",
    "OverlayWindow",
    "UnsupportedGeometryProvider",
    "open_overlay",
    "other_screens_nearest_first",
]
