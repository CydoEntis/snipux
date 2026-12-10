"""The image editor's footer."""

from __future__ import annotations

from ..annotate import PageFooter
from ..winchrome import AccentButton, SecondaryButton, WinWindow
from ..i18n import tr


class ReviewFooter(PageFooter):
    def __init__(self, window: WinWindow):
        self.backdrop_button = SecondaryButton(tr("Backdrop"))
        self.save_as_button = SecondaryButton(tr("Save As…"))
        self.save_button = AccentButton(tr("Save"))
        super().__init__(
            window, self.save_as_button, self.save_button, first=self.backdrop_button
        )
        self.backdrop_button.setToolTip(
            tr("Put the picture on a background, with round corners and a shadow")
        )
        self.copy_button.setToolTip(tr("Copy the picture, with what is drawn on it (Ctrl+C)"))
        self.save_button.setToolTip(tr("Save the picture, with what is drawn on it (Ctrl+S)"))
