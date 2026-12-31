"""What was copied and saved, on screen: opening it, and keeping it current."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtGui import QImage

from snipux import history, platform, setup_desktop
from snipux.app.recents.actions import Done, EntryActions
from snipux.app.recents.copies import RecentCopies
from snipux.app.recents.saves import RecentSaves
from snipux.app.tray.icon import TrayIcon
from snipux.webui import dress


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
        # The one last acted on, and when.
        self._used: tuple[history.Entry, datetime] | None = None
        saves.changed.connect(self.refresh)
        actions.deletes.changed.connect(self.refresh)
        actions.said.connect(self._say)

    def open(self) -> None:
        """Put it up, or bring back the one already open."""
        if self.overlay is not None and self.overlay.isVisible():
            self.overlay.raise_()
            self.overlay.activateWindow()
            return
        copied, saved, pinned = self._lists()
        overlay = history.RecentsOverlay(
            copied, saved, setup_desktop.load_recents_style(), self._word_index(),
            pinned=pinned, details=setup_desktop.load_capture_details(),
        )
        overlay.acted.connect(self._on_acted)
        overlay.joined.connect(self._on_joined)
        overlay.compared.connect(self._on_compared)
        overlay.undo_asked.connect(self._on_undo)
        overlay.destroyed.connect(self._forget)
        self.overlay = overlay
        dress(overlay, "recents", window_has_the_keys=True)
        overlay.show_over_active_screen(self._tray.qt.geometry())
        self._select_last_used()

    def toggle(self) -> None:
        """What its shortcut means: put it up, or away if it is up."""
        if self.overlay is not None and self.overlay.isVisible():
            self.overlay.roll_up()
        else:
            self.open()

    def close(self) -> None:
        if self.overlay is not None:
            self.overlay.close()

    def refresh(self, *, falls: bool = False) -> None:
        """`falls`: something was deleted, and is seen to go."""
        if self.overlay is not None:
            copied, saved, pinned = self._lists()
            self.overlay.refresh(
                copied, saved, pinned, setup_desktop.load_capture_details(), falls=falls
            )

    def _lists(self) -> tuple[list, list[Path], list]:
        """What there is to show, without what is being deleted."""
        shown = self._actions.deletes.hides
        pinned = self._actions.pinned.entries()
        copied = [
            item for item in self._copies.live()
            # A copy of a pinned one is the pinned one.
            if not item.pin_id and item.saved_as not in pinned
        ]
        return (
            [item for item in copied if not shown(item)],
            [path for path in self._saves.existing() if not shown(path)],
            [entry for entry in pinned if not shown(entry)],
        )

    def _select_last_used(self) -> None:
        """What was last used, unless something has been captured since; the
        newest otherwise, which is selected already."""
        if self._used is None:
            return
        entry, at = self._used
        newest = self.overlay.rail.entries[:1]
        if newest and history.taken_at(newest[0]) <= at:
            self.overlay.select(entry)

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
        self._used = (entry, datetime.now())
        self._carry_out(self._actions.do(action, entry))

    def _on_undo(self) -> None:
        self._carry_out(self._actions.undo())

    def _carry_out(self, done: Done) -> None:
        if done.close:
            self.close()
            return
        # Only a delete can be undone.
        self.refresh(falls=done.undoable)
        if done.select is not None:
            self._used = (done.select, datetime.now())
            self.overlay.select(done.select)
        if done.said:
            self.overlay.say(done.said, undo=done.undoable)

    def _say(self, text: str) -> None:
        if self.overlay is not None and self.overlay.isVisible():
            self.overlay.say(text)

    def _on_joined(self, action: history.Action, picture: QImage) -> None:
        self._actions.do_joined(action, picture)
        self.close()

    def _on_compared(self, action: history.Action, picture: QImage) -> None:
        self._actions.do_compared(action, picture)
        self.close()
