"""Which session this is, asked each time and never assumed.

Both ask Qt as well as the environment. An offscreen or minimal Qt platform
has no shell around it, whatever `XDG_SESSION_TYPE` still says about the login
session -- and the headless suite runs inside a real one. Without that it
would shell out to `xprop` or `hyprctl` and inset chrome by a developer's own
bar, which is a test that passes or fails depending on whose desk it runs on.
"""

from __future__ import annotations

from PySide6.QtGui import QGuiApplication

from snipux import capture, setup_desktop


def on_hyprland_wayland() -> bool:
    return (
        capture.detect_session_type() == "wayland"
        and QGuiApplication.platformName() == "wayland"
        and setup_desktop.is_hyprland_session()
    )


def on_x11() -> bool:
    return (
        capture.detect_session_type() == "x11"
        and QGuiApplication.platformName() == "xcb"
    )


def on_kde_wayland() -> bool:
    return (
        capture.detect_session_type() == "wayland"
        and QGuiApplication.platformName() == "wayland"
        and setup_desktop.is_kde_session()
    )
