"""Telling the user something, outside any window."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import QSystemTrayIcon

from snipux import log, platform, setup_desktop
from snipux.app.tray.artwork import load_app_icon
from snipux.app.tray.icon import TrayIcon

# More than any notification draws one.
_THUMBNAIL_PX = 256


class Notices:
    """The tray's balloon, or a desktop notification of our own where there
    is no icon to hang one from."""

    def __init__(self, tray: TrayIcon):
        self._tray = tray

    def say(self, message: str, picture: QImage | None = None) -> None:
        """Tell the user how something they asked for went. `picture` is
        what it was about, shown beside the words where there is a tray."""
        self.notify(message, picture=picture)

    def confirm(self, message: str, picture: QImage | None = None) -> None:
        """Say that something was copied or saved, which Settings can switch
        off. Anything that went wrong is `say` or `warn`."""
        if setup_desktop.load_confirmations():
            self.say(message, picture)

    def warn(self, message: str) -> None:
        self.notify(message, warning=True)

    def notify(
        self, message: str, *, title: str = "Snipux", warning: bool = False,
        picture: QImage | None = None,
    ) -> None:
        """What a warning says is kept in the log as well whenever there is
        no icon, and so is anything the desktop has no other way to show."""
        if self._tray.shown:
            # Not `MessageIcon.Information`: that is a blue "i" which says
            # nothing about whose message it is.
            icon = QSystemTrayIcon.MessageIcon.Warning if warning else _icon_of(picture)
            self._tray.show_message(title, message, icon)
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


def _icon_of(picture: QImage | None) -> QIcon:
    if picture is None or picture.isNull():
        return load_app_icon()
    return QIcon(QPixmap.fromImage(picture.scaled(
        _THUMBNAIL_PX, _THUMBNAIL_PX,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )))
