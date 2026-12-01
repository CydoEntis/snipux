"""The clothesline: opening it, and keeping it current."""

from __future__ import annotations

from snipux import history
from snipux.app.recents.actions import EntryActions
from snipux.app.recents.copies import RecentCopies
from snipux.app.recents.saves import RecentSaves


class Clothesline:
    """The one overlay, while it is open."""

    def __init__(self, copies: RecentCopies, saves: RecentSaves, actions: EntryActions):
        self._copies = copies
        self._saves = saves
        self._actions = actions
        self.overlay: history.ClotheslineOverlay | None = None
        saves.changed.connect(self.refresh)

    def open(self) -> None:
        """Put it up, or bring back the one already open."""
        if self.overlay is not None and self.overlay.isVisible():
            self.overlay.raise_()
            self.overlay.activateWindow()
            return
        overlay = history.ClotheslineOverlay(self._copies.live(), self._saves.existing())
        overlay.acted.connect(self._on_acted)
        overlay.destroyed.connect(self._forget)
        self.overlay = overlay
        overlay.show_over_active_screen()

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

    def _forget(self) -> None:
        if self.overlay is not None and self.overlay.is_gone():
            self.overlay = None

    def _on_acted(self, action: history.Action, entry: history.Entry) -> None:
        if self._actions.do(action, entry):
            self.close()
        else:
            self.refresh()
