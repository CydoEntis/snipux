"""The image editor's footer."""

from __future__ import annotations

from ..annotate import PageFooter
from ..winchrome import AccentButton, SecondaryButton, WinWindow


class ReviewFooter(PageFooter):
    def __init__(self, window: WinWindow):
        self.backdrop_button = SecondaryButton("Backdrop")
        self.save_as_button = SecondaryButton("Save As…")
        self.save_button = AccentButton("Save")
        super().__init__(
            window, self.save_as_button, self.save_button, first=self.backdrop_button
        )
        self.backdrop_button.setToolTip(
            "Put the picture on a background, with round corners and a shadow"
        )
        self.copy_button.setToolTip("Copy the picture, with what is drawn on it (Ctrl+C)")
        self.save_button.setToolTip("Save the picture, with what is drawn on it (Ctrl+S)")
