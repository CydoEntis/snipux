"""Showing the app's ordinary windows, and letting go of closed ones."""

from __future__ import annotations

import gc
import weakref
from typing import Callable

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QWidget

from snipux import platform


def release_closed() -> None:
    """Free a closed pin, review window or player now, not whenever the
    cycle collector gets to it.

    Dropping it from the controller's list does not free it. The `closed`
    connection that got us here is a lambda holding the window, kept alive
    by the window, and the windows wire lambdas and callbacks of their own
    the same way -- so only the collector can free one, and with it the
    full-size picture or decoder it holds: 59 MB for one pinned 5K desktop.
    Left alone, the collector's full passes get rarer the longer the
    process lives, and in a session of days a closed window stayed.

    So one pass is asked for, on the next turn of the event loop -- not
    here, which is inside the window's own `closeEvent` and no place to
    delete it. Measured at 2.5 ms with ~35,000 objects alive.

    Not `deleteLater()`: once the Qt object is gone the collector can no
    longer see the window's connections, and the Python half -- the half
    holding the picture -- is then never freed at all. Measured, and worse
    than what this replaces.
    """
    QTimer.singleShot(0, gc.collect)


def forget_when_closed(window: QWidget, forget: Callable[[QWidget], None]) -> None:
    """Call `forget(window)` once `window` emits `closed`.

    The connection holds only a weak reference: PySide6 keeps a connected
    callable on the C++ side, out of the collector's sight, so a lambda or
    `partial` holding the window would keep it, and its picture, for good.
    """
    held = weakref.ref(window)
    window.closed.connect(lambda: forget(held()))


def present(window: QWidget) -> None:
    """Show `window` in front, with the keyboard."""
    window.show()
    window.raise_()
    window.activateWindow()
    platform.current.take_keyboard_focus(window)
