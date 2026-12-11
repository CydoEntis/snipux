"""Putting the recents up over the monitor in use."""

from __future__ import annotations

from PySide6.QtCore import QRect
from PySide6.QtGui import QCursor, QGuiApplication, QScreen
from PySide6.QtWidgets import QWidget

from .. import platform
from ..capture import detect_session_type


def screen_in_use() -> QScreen | None:
    focused = platform.current.active_screen_geometry()
    point = QCursor.pos() if focused is None else focused.center()
    return QGuiApplication.screenAt(point) or QGuiApplication.primaryScreen()


def is_left_of(tray: QRect, screen: QRect) -> bool:
    """Whether the tray is on the left half of `screen`. One that is not on it,
    or not known, is on the right, where it mostly is."""
    if tray.isEmpty() or not screen.contains(tray.center()):
        return False
    return tray.center().x() < screen.center().x()


def show_over(widget: QWidget, screen: QScreen | None, *, blurred: bool = True) -> None:
    """Over the whole of `screen`. Elsewhere than on Wayland a window goes
    where it asks to; there only the compositor can say, and a fullscreen
    window is the one it says it of."""
    if screen is not None:
        # Logical, virtual-desktop coordinates, both of them.
        widget.setGeometry(screen.geometry())
    if screen is not None and detect_session_type() == "wayland":
        _fill(widget, screen, blurred)
    else:
        widget.show()
    widget.raise_()
    widget.activateWindow()
    platform.current.take_keyboard_focus(widget)


def _fill(widget: QWidget, screen: QScreen, blurred: bool) -> None:
    placed = platform.current.place_capture_overlay(widget, screen)
    # Before it is on screen, so no frame of it is blurred that should not be.
    platform.current.set_blur_behind(widget, blurred)
    # Or a maximised window under it drops to its own size.
    platform.current.keep_others_maximised(widget)
    # The native window has to exist for its screen to be set.
    widget.winId()
    handle = widget.windowHandle()
    if handle is not None:
        handle.setScreen(screen)
    if placed:
        widget.show()
    else:
        widget.showFullScreen()
