"""The history panel: opening it, and what a click in it does."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtGui import QImage, QImageReader

from snipux import history, output, platform
from snipux.app.notices import Notices
from snipux.app.recents.copies import RecentCopies
from snipux.app.recents.saves import RecentSaves


class HistoryPanels:
    """The one panel, while it is open."""

    def __init__(self, copies: RecentCopies, saves: RecentSaves, notices: Notices):
        self._copies = copies
        self._saves = saves
        self._notices = notices
        self.panel: history.HistoryPanel | None = None

    def open(self) -> None:
        """Show the history panel, or bring back the one already open."""
        if self.panel is not None and self.panel.isVisible():
            self.panel.raise_()
            self.panel.activateWindow()
            return
        panel = history.HistoryPanel(self._copies.live(), self._saves.existing())
        panel.copy_requested.connect(self._on_copy)
        panel.open_requested.connect(self._on_open)
        panel.destroyed.connect(self._forget)
        self.panel = panel
        panel.show_beside_tray()
        platform.current.take_keyboard_focus(panel)

    def refresh(self) -> None:
        if self.panel is not None:
            self.panel.refresh(self._copies.live(), self._saves.existing())

    def _forget(self) -> None:
        if self.panel is not None and self.panel.is_gone():
            self.panel = None

    def _close(self) -> None:
        if self.panel is not None:
            self.panel.close()

    def _on_copy(self, entry) -> None:
        """A click in the panel: a copy goes back on the clipboard as it
        was; a saved file goes on as its picture, or as the file itself for
        a recording -- the same two shapes a fresh one would have had."""
        copied = (
            self._copy_saved(entry) if isinstance(entry, Path) else self._copy_again(entry)
        )
        if not copied:
            return
        self._close()
        self._notices.say("Copied to clipboard")

    def _copy_saved(self, path: Path) -> bool:
        if not self._copies.still_there(path):
            self._saves.changed.emit()
            self.refresh()
            return False
        image = QImage()
        if path.suffix.lower() not in history.VIDEO_SUFFIXES:
            image = QImageReader(str(path)).read()
        if image.isNull():
            output.copy_file_to_clipboard(path)
        else:
            output.copy_image_to_clipboard(image)
        return True

    def _copy_again(self, item) -> bool:
        if item.kind == "file" and not self._copies.still_there(item.value):
            self.refresh()
            return False
        output.recopy(item)
        return True

    def _on_open(self, path: Path) -> None:
        self._close()
        self._saves.open(path)
