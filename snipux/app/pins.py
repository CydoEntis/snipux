"""Snips pinned on top of everything else."""

from __future__ import annotations

from PySide6.QtCore import QRect
from PySide6.QtGui import QImage

from snipux import platform
from snipux.app.windows import forget_when_closed, release_closed
from snipux.pin import PinWindow


class Pins:
    """Every pin on screen, held because a parentless widget is fair game for
    the GC while its window is still up."""

    def __init__(self):
        self.windows: list[PinWindow] = []

    def show(self, image: QImage, rect: QRect) -> None:
        """Pin `image` at exactly the selection's own `rect`.

        A copy of the image, not the overlay's own: the overlay is about to
        close, and `rendered_image()` hands back a `QImage` backed by buffers
        it owns.
        """
        pin = PinWindow(image.copy(), rect)
        self.windows.append(pin)
        forget_when_closed(pin, self._forget)
        platform.current.show_pin(pin, rect)

    def _forget(self, window) -> None:
        if window in self.windows:
            self.windows.remove(window)
            release_closed()
