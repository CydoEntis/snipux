"""Which clicks on the tray icon mean something."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QSystemTrayIcon


class TrayClicks(QObject):
    """A click asks for Settings.

    Windows reports a double click as `Trigger` then `DoubleClick`; the first
    has already done it, so the second is ignored. So is `MiddleClick`: it
    pastes on X11, and a paste gesture that opened a window would be a
    surprise.

    GNOME's indicator sends no clicks at all and only opens the menu, which
    is why Settings is a menu row too.
    """

    clicked = Signal()

    def on_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.clicked.emit()
