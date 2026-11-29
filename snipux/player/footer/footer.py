"""The footer: the status on the left, the buttons on the right."""

from __future__ import annotations

from ...winchrome import SecondaryButton, WinWindow
from .exportbutton import SplitExportButton
from .status import FooterStatus


class PlayerFooter:
    """Put in `window`'s footer. The window connects the buttons."""

    def __init__(self, window: WinWindow):
        self.status = FooterStatus(window.footer_text_width)
        window.footer_left.addWidget(self.status)
        self._make_buttons()
        for button in (
            self.open_button, self.edit_button, self.crop_button, self.copy_button,
            self.folder_button, self.export_button,
        ):
            window.footer_right.addWidget(button)

    def _make_buttons(self) -> None:
        self.open_button = SecondaryButton("Open…")
        self.open_button.setToolTip("Open another recording in this window (Ctrl+O)")
        self.edit_button = SecondaryButton("Edit")
        self.edit_button.setToolTip("Draw on the recording, or cover part of it")
        self.crop_button = SecondaryButton("Crop")
        self.crop_button.setToolTip("Keep only part of the picture")
        self.copy_button = SecondaryButton("Copy file")
        self.copy_button.setToolTip(
            "Copies a file reference -- pastes into a chat or folder, "
            "not an image editor. An unexported edit is exported first."
        )
        self.folder_button = SecondaryButton("Show in Folder")
        self.export_button = SplitExportButton()
        self.export_button.setToolTip("Write the edited clip to a new file (Ctrl+S)")

    def offer(self, has_video: bool) -> None:
        """Grey out everything that acts on a recording until one is open."""
        self._offer_changes(has_video)
        self.folder_button.setEnabled(has_video)

    def refuse_changes(self) -> None:
        """Nothing decodes, so an export or a copy would only hand on the
        same broken file. Show in Folder stays, to go and delete it."""
        self._offer_changes(False)

    def _offer_changes(self, offered: bool) -> None:
        for button in (
            self.edit_button, self.crop_button, self.copy_button, self.export_button
        ):
            button.setEnabled(offered)
