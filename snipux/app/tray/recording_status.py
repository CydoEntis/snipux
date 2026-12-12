"""What the tray says about a recording."""

from __future__ import annotations

from typing import Callable

from snipux.app.tray.icon import TrayIcon
from snipux.app.tray.menu import TrayMenu


class RecordingStatus:
    """The one surface that survives a full-screen recording, whose bar
    structurally cannot stay up."""

    def __init__(self, icon: TrayIcon, menu: TrayMenu):
        self._icon = icon
        self._menu = menu
        # Told when a recording is over, however it ended.
        self.on_ended: Callable[[], None] = lambda: None

    @property
    def is_visible(self) -> bool:
        return self._icon.shown

    def started(self) -> None:
        self._icon.show_recording()
        self._menu.show_recording()

    def show_elapsed(self, text: str) -> None:
        self._icon.set_tooltip(text)

    def ended(self) -> None:
        self._icon.show_idle()
        self._menu.show_idle()
        self.on_ended()
