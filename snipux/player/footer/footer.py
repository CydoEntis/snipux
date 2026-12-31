"""The player's footer: how it stands on the left, Copy and Export on the
right."""

from __future__ import annotations

from ...annotate import FooterStatus
from ...annotate.splitbutton import footer_button
from ...i18n import tr
from ...winchrome import WinWindow
from .exportbutton import SplitExportButton

_HEIGHT = 52


class PlayerFooter:
    """Put in `window`'s footer. The window connects what is on it."""

    def __init__(self, window: WinWindow):
        window.footer.setFixedHeight(_HEIGHT)
        self.status = FooterStatus(window.footer_text_width, inline=True)
        window.footer_left.addWidget(self.status)
        # Only a window of its own has this: the editor has the one Open….
        self.open_button = footer_button(tr("Open…"), icon="folder")
        self.open_button.setToolTip(tr("Open another file in this window (Ctrl+O)"))
        self.copy_button = footer_button(tr("Copy"), icon="copy")
        self.copy_button.setToolTip(
            tr(
                "Copies the file (Ctrl+C) — pastes into a chat or folder, "
                "not an image editor. An unexported edit is exported first."
            )
        )
        self.export_button = SplitExportButton()
        self.export_button.setToolTip(tr("Write the edited clip to a new file (Ctrl+S)"))
        for widget in (self.open_button, self.copy_button, self.export_button):
            window.footer_right.addWidget(widget)

    def offer(self, has_document: bool) -> None:
        """Grey out what there is nothing to do it to."""
        for widget in (self.copy_button, self.export_button):
            widget.setEnabled(has_document)
