"""What the overlay's window is made of."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QObject

if TYPE_CHECKING:
    from snipux.overlay.window import OverlayWindow


class OverlayPart(QObject):
    """One concern of an `OverlayWindow`, holding that concern's state.

    Reaches the window, and through it the other parts, as its Qt parent
    rather than by a Python reference: `self._window = window` would close a
    cycle, so a dropped overlay would wait for a GC pass -- still mapped,
    and taking the mouse events meant for its successor.
    """

    def __init__(self, window: OverlayWindow):
        super().__init__(window)

    @property
    def window(self) -> OverlayWindow:
        return self.parent()
