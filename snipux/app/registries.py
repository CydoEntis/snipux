"""Which capture backends and window-geometry providers this machine gets."""

from __future__ import annotations

from snipux import platform
from snipux.capture import (
    BackendRegistry,
    GeometryProvider,
    HyprlandWindowGeometryProvider,
    KWinWindowGeometryProvider,
    UnsupportedGeometryProvider,
    WindowsWindowGeometryProvider,
    X11WindowGeometryProvider,
    XwininfoWindowGeometryProvider,
)


def build_default_registry() -> BackendRegistry:
    """Construct the `BackendRegistry` the real app uses.

    Delegates to the platform seam (SNX-86) rather than branching on
    `detect_session_type()` here itself -- `platform.current` already knows
    what it can capture with (Linux's own Wayland/X11/both selection lives
    in `platform.linux.LinuxPlatform.build_capture_registry`; a platform
    with nothing implemented yet, like Windows or macOS, answers with a
    registry that says so rather than an empty one or a raised error).
    """
    return platform.current.build_capture_registry()


def geometry_provider_classes() -> tuple[type, ...]:
    """The real providers `build_default_geometry_provider` tries, in order.

    Its own function so the list has one home. `tests/test_capture.py`
    checks that every class named here answers everything `overlay`
    calls on a provider -- these duck-type `GeometryProvider`, so its
    defaulted methods never reach them -- and a provider added here is
    checked without anyone remembering to add it there too. Built on each
    call rather than held as a module constant, so a test that monkeypatches
    one of these names is still the class that gets tried.
    """
    return (
        HyprlandWindowGeometryProvider,
        KWinWindowGeometryProvider,
        X11WindowGeometryProvider,
        XwininfoWindowGeometryProvider,
        WindowsWindowGeometryProvider,
    )


def build_default_geometry_provider() -> GeometryProvider:
    """Construct the `GeometryProvider` the real app uses for window mode.

    Tried in order, the same way capture backends are: Hyprland IPC on its
    Wayland session, a KWin script on Plasma's, then `wmctrl` first for
    its curated window list, then `xwininfo` (x11-utils, which a GNOME
    session already has) so a stock Ubuntu without `wmctrl` still gets
    Window mode instead of silently falling back to Region, then
    `WindowsWindowGeometryProvider` (SNX-90), which answers unconditionally
    on `win32` since Windows has no "no client may enumerate other
    windows" restriction to work around in the first place. Any other
    Wayland, or a machine with none of the above, gets
    `UnsupportedGeometryProvider` and
    degrades to plain rectangle dragging exactly as it does without a
    provider at all. The choice is made here rather than in overlay so
    overlay never needs to import anything platform-specific — per
    CLAUDE.md, platform-specific code stays confined to capture, and
    the entry layer already picks between platform-specific
    implementations for `registry`.
    """
    for provider_class in geometry_provider_classes():
        provider = provider_class()
        if provider.is_available():
            return provider
    return UnsupportedGeometryProvider()
