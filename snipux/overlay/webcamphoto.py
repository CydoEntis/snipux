"""Webcam: a still picture from the camera, taken once this overlay has closed.

This part ends with the hand-off. It takes no picture itself: what picks the
camera up and keeps a frame is `snipux.app.webcam`.
"""

from __future__ import annotations

from typing import Callable

from snipux.overlay.part import OverlayPart


class WebcamPhoto(OverlayPart):
    def __init__(self, window, on_requested: Callable[[], None] | None):
        super().__init__(window)
        self.on_requested = on_requested

    def begin(self) -> None:
        """Chosen from the chooser, which fires it at once, so there is nothing
        to aim at: hand over and go, as Scroll does once its region is framed."""
        if self.on_requested is None:
            return
        self.on_requested()
        self.window.close()
