"""The registries a platform captures with."""

from __future__ import annotations

from typing import Callable

from .gnome_shell import GnomeShellHelperBackend
from .grim import GrimBackend
from .kwin import KWinScreenShotBackend
from .portal import PortalScreenshotBackend
from .qt_native import QtNativeWindowsBackend, QtNativeX11Backend
from .registry import BackendRegistry
from .session import detect_session_type
from .win32_gdi import Win32GdiBackend
from .win32_monitors import Win32MonitorsBackend
from .x11_tools import ImportBackend, MaimBackend, ScrotBackend


def build_x11_registry() -> BackendRegistry:
    """The real X11 `BackendRegistry`: qt-native, maim, import, scrot."""
    registry = BackendRegistry()
    registry.add(QtNativeX11Backend())
    registry.add(MaimBackend())
    registry.add(ImportBackend())
    registry.add(ScrotBackend())
    return registry


def build_wayland_registry(
    kwin_refused: Callable[[], bool] | None = None,
) -> BackendRegistry:
    """The real Wayland `BackendRegistry`: KWin's screenshot service, grim,
    portal, gnome-shell-helper.

    KWin's comes first and answers only on Plasma. `kwin_refused` is what it
    calls when KWin will not let this program take screenshots, and True
    from it is worth asking again -- see `KWinScreenShotBackend`.
    """
    registry = BackendRegistry()
    registry.add(KWinScreenShotBackend(on_denied=kwin_refused))
    registry.add(GrimBackend())
    registry.add(PortalScreenshotBackend())
    registry.add(GnomeShellHelperBackend())
    return registry


def build_linux_registry(kwin_refused: Callable[[], bool] | None = None) -> BackendRegistry:
    """The real Linux `BackendRegistry`, chosen by `detect_session_type()`.

    Wayland gets `build_wayland_registry()`, X11 gets `build_x11_registry()`,
    and an unrecognised session type gets both, concatenated -- every
    backend already gates itself with its own `is_available()`, so offering
    both lets whatever is actually installed be found instead of failing
    outright because the session type couldn't be determined. This is what
    `platform.linux.LinuxPlatform.build_capture_registry()` (SNX-86) calls;
    it used to be `app.build_default_registry()`'s own logic before that
    choice moved behind the platform seam.
    """
    session_type = detect_session_type()
    if session_type == "wayland":
        return build_wayland_registry(kwin_refused)
    if session_type == "x11":
        return build_x11_registry()

    registry = BackendRegistry()
    for backend in build_wayland_registry(kwin_refused):
        registry.add(backend)
    for backend in build_x11_registry():
        registry.add(backend)
    return registry


def build_windows_registry() -> BackendRegistry:
    """The real Windows `BackendRegistry`: the parallel per-monitor grab
    first because it is the fastest, then qt-native, then the single-blit
    GDI fallback for whenever neither covers the whole virtual desktop.
    """
    registry = BackendRegistry()
    registry.add(Win32MonitorsBackend())
    registry.add(QtNativeWindowsBackend())
    registry.add(Win32GdiBackend())
    return registry
