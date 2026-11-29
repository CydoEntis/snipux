"""Telling one click on the tray icon from two."""

from __future__ import annotations

from PyQt6.QtCore import QObject, QTimer, pyqtSignal
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QSystemTrayIcon


class TrayClicks(QObject):
    """One click asks for the history panel, two for Settings.

    Windows reports a double click as `Trigger` then `DoubleClick`, so the
    single click waits out the double-click interval first: acted on at once,
    the panel would appear under every Settings window too.

    GNOME's indicator sends no clicks at all and only opens the menu, which
    is why both are menu rows too. `MiddleClick` is deliberately ignored: it
    pastes on X11, and a paste gesture that opened a window would be a
    surprise.
    """

    clicked = pyqtSignal()
    doubleClicked = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._single = QTimer(self)
        self._single.setSingleShot(True)
        self._single.timeout.connect(self.clicked)

    def on_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self._single.stop()
            self.doubleClicked.emit()
        elif reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._single.start(QGuiApplication.styleHints().mouseDoubleClickInterval())
