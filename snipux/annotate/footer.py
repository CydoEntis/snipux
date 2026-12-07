"""A page's footer: how it stands on the left, what can be done on the right."""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from ..winchrome import SecondaryButton, WinWindow
from .status import FooterStatus
from ..i18n import tr


class PageFooter:
    """Put in `window`'s footer, the same for a screenshot and a recording up
    to the last buttons, `saving`: how each is written to a file. The window
    connects them."""

    def __init__(self, window: WinWindow, *saving: QWidget, first: QWidget | None = None):
        """`first` is something else that can be done to the document."""
        extra = () if first is None else (first,)
        self._doing = (*extra, *saving)
        self.status = FooterStatus(window.footer_text_width)
        window.footer_left.addWidget(self.status)
        self.open_button = SecondaryButton(tr("Open…"))
        self.open_button.setToolTip(tr("Open another file in this window (Ctrl+O)"))
        self.folder_button = SecondaryButton(tr("Show in Folder"))
        self.copy_button = SecondaryButton(tr("Copy"))
        for button in (
            *extra, self.open_button, self.folder_button, self.copy_button, *saving
        ):
            window.footer_right.addWidget(button)

    def offer(self, has_document: bool, *, has_file: bool) -> None:
        """Grey out what there is nothing to do it to."""
        for button in (self.copy_button, *self._doing):
            button.setEnabled(has_document)
        self.folder_button.setEnabled(has_file)
