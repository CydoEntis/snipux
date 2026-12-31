"""The footer's primary action."""

from __future__ import annotations

from PySide6.QtCore import Signal

from ...annotate.splitbutton import SplitButton
from ...i18n import tr

# What the face names each format by: the file it writes, in any language.
_FACES = {"webm": "WebM", "mp4": "MP4", "gif": "GIF", "frame": "PNG", "m4a": "M4A"}


class SplitExportButton(SplitButton):
    """`Export MP4` with a caret for everything else.

    Export is the primary here, unlike the image editor: trimming
    re-encodes, so a file must be written, and a clipboard-only result would
    be a lie about what happened.
    """

    triggered = Signal()
    menu_requested = Signal()

    def __init__(self):
        super().__init__(tr("Export {format}", format=_FACES["mp4"]), tr("More ways to export"),
                         "accent", "save")
        self._format = "mp4"
        self._busy = False
        self.main.clicked.connect(self.triggered)
        self.caret.clicked.connect(self.menu_requested)

    @property
    def face(self) -> str:
        return self.main.text()

    def set_format(self, format_id: str) -> None:
        if format_id in _FACES:
            self._format = format_id
        self._show()

    def show_busy(self, busy: bool) -> None:
        """One export at a time: the button says there is one."""
        self._busy = busy
        self.main.setEnabled(not busy)
        self.caret.setEnabled(not busy)
        self._show()

    def _show(self) -> None:
        said = tr("Exporting…") if self._busy else tr("Export {format}", format=_FACES[self._format])
        self.main.setText(said)
