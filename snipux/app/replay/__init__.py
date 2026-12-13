"""Instant replay, as the resident app has it: the buffer behind the tray's
ring, the shortcut that saves what it holds, and the tidying of old saves.
`snipux/replay/` is the recording underneath; this decides when it runs."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

from snipux import setup_desktop
from snipux.pro import gate
from snipux.app.replay.buffering import Buffering
from snipux.app.replay.card import ReplayCard
from snipux.app.replay.folders import empty_buffer_folders
from snipux.app.replay.landing import ReplayLanding
from snipux.app.replay.lengths import keep_label
from snipux.app.replay.saving import ReplaySaving
from snipux.app.replay.tidying import ReplayTidying

# What changes the recording itself, and so starts it again.
_RESTARTED_BY = {
    "replay_enabled", "replay_keep", "replay_resolution", "replay_frame_rate",
    "replay_quality", "replay_sound", "replay_monitor",
}


class InstantReplay:
    def __init__(
        self, recorders: Callable, tray, menu, notices, saves, editors, cards,
        entry_actions, geometry,
    ):
        self.buffering = Buffering(recorders, notices)
        card = ReplayCard(cards, editors, saves, notices, entry_actions)
        landing = ReplayLanding(saves, editors, notices, card, entry_actions)
        self.saving = ReplaySaving(self.buffering, geometry, notices, landing)
        self.tidying = ReplayTidying()
        self._tray = tray
        self._menu = menu
        self.buffering.changed.connect(self._show)
        menu.replay_save_action.triggered.connect(self.save)
        menu.replay_toggle_action.triggered.connect(self.toggle)
        menu.replay_folder_action.triggered.connect(self.open_folder)

    def begin(self) -> None:
        """Once the app is resident. What a last run left is never kept."""
        empty_buffer_folders()
        self.tidying.start()
        if setup_desktop.load_replay_enabled():
            self.buffering.start()

    def save(self) -> None:
        if gate.allow("instant_replay"):
            self.saving.save()

    def toggle(self) -> None:
        if not self.buffering.is_on and not gate.allow("instant_replay"):
            return
        setup_desktop.save_replay_enabled(not self.buffering.is_on)
        self.buffering.apply_settings()

    def open_folder(self) -> None:
        folder = setup_desktop.load_replay_folder()
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def on_settings_saved(self, name: str | None) -> None:
        if name in _RESTARTED_BY:
            self.buffering.apply_settings()
        elif name == "replay_cleanup" or name == "replay_cleanup_days":
            self.tidying.tidy_now()

    def hold(self) -> None:
        """A normal recording is about to start."""
        self.buffering.hold()

    def release(self) -> None:
        self.buffering.release()

    def shut_down(self) -> None:
        """Quitting: the buffer is deleted, never kept for the next run."""
        self.saving.cancel()
        self.buffering.stop()

    def _show(self) -> None:
        on = self.buffering.is_on
        self._tray.show_buffering(on)
        self._menu.show_replay(on, keep_label(setup_desktop.load_replay_keep()))
