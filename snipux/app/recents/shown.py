"""What was copied and saved, on screen: opening it, and keeping it current."""

from __future__ import annotations

from PySide6.QtGui import QImage

from snipux import history, platform, setup_desktop
from snipux.app.recents.actions import EntryActions
from snipux.app.recents.copies import RecentCopies
from snipux.app.recents.saves import RecentSaves
from snipux.app.tray.icon import TrayIcon


class ShownRecents:
    """The one overlay, while it is open."""

    def __init__(
        self,
        tray: TrayIcon,
        copies: RecentCopies,
        saves: RecentSaves,
        actions: EntryActions,
    ):
        self._tray = tray
        self._copies = copies
        self._saves = saves
        self._actions = actions
        self.overlay: history.RecentsOverlay | None = None
        # Kept from one opening to the next, as what is read takes a while.
        self._words: history.WordIndex | None = None
        saves.changed.connect(self.refresh)

    def open(self) -> None:
        """Put it up, or bring back the one already open."""
        if self.overlay is not None and self.overlay.isVisible():
            self.overlay.raise_()
            self.overlay.activateWindow()
            return
        overlay = history.RecentsOverlay(
            self._copies.live(), self._saves.existing(),
            setup_desktop.load_recents_style(), self._word_index(),
        )
        overlay.acted.connect(self._on_acted)
        overlay.joined.connect(self._on_joined)
        overlay.compared.connect(self._on_compared)
        overlay.destroyed.connect(self._forget)
        self.overlay = overlay
        overlay.show_over_active_screen(self._tray.qt.geometry())

    def toggle(self) -> None:
        """What its shortcut means: put it up, or away if it is up."""
        if self.overlay is not None and self.overlay.isVisible():
            self.close()
        else:
            self.open()

    def close(self) -> None:
        if self.overlay is not None:
            self.overlay.close()

    def refresh(self) -> None:
        if self.overlay is not None:
            self.overlay.refresh(self._copies.live(), self._saves.existing())

    def _word_index(self) -> history.WordIndex:
        current = platform.current
        if self._words is None or self._words.can_read != current.recognizes_text():
            recognize = current.recognize_text if current.recognizes_text() else None
            self._words = history.WordIndex(recognize)
        return self._words

    def _forget(self) -> None:
        if self.overlay is not None and self.overlay.is_gone():
            self.overlay = None

    def _on_acted(self, action: history.Action, entry: history.Entry) -> None:
        if self._actions.do(action, entry):
            self.close()
        else:
            self.refresh()

    def _on_joined(self, action: history.Action, picture: QImage) -> None:
        self._actions.do_joined(action, picture)
        self.close()

    def _on_compared(self, action: history.Action, picture: QImage) -> None:
        self._actions.do_compared(action, picture)
        self.close()
