"""Telling the user something, outside any window."""

from __future__ import annotations

from PyQt6.QtWidgets import QSystemTrayIcon

from snipux import log, platform
from snipux.app.tray.icon import TrayIcon


class Notices:
    """The tray's balloon, or a desktop notification of our own where there
    is no icon to hang one from."""

    def __init__(self, tray: TrayIcon):
        self._tray = tray

    def say(self, message: str) -> None:
        """Tell the user how something they asked for went."""
        self.notify(message)

    def warn(self, message: str) -> None:
        self.notify(message, warning=True)

    def notify(
        self, message: str, *, title: str = "Snipux", warning: bool = False
    ) -> None:
        """What a warning says is kept in the log as well whenever there is
        no icon, and so is anything the desktop has no other way to show."""
        if self._tray.shown:
            icon = QSystemTrayIcon.MessageIcon
            self._tray.show_message(
                title, message, icon.Warning if warning else icon.Information
            )
            return
        line = message if title == "Snipux" else f"{title}: {message}"
        notified = platform.current.notify(title, message)
        if not notified and self._tray.available:
            self._tray.show_for_one_balloon(title, message)
            notified = True
        if warning or not notified:
            log.note(line)
        else:
            print(line)
