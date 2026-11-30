"""The player's footer."""

from __future__ import annotations

from ...annotate import PageFooter
from ...winchrome import WinWindow
from .exportbutton import SplitExportButton


class PlayerFooter(PageFooter):
    def __init__(self, window: WinWindow):
        self.export_button = SplitExportButton()
        super().__init__(window, self.export_button)
        self.copy_button.setToolTip(
            "Copies the file (Ctrl+C) -- pastes into a chat or folder, "
            "not an image editor. An unexported edit is exported first."
        )
        self.export_button.setToolTip("Write the edited clip to a new file (Ctrl+S)")
