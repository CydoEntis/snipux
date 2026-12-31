"""The tray icon: whether there is anywhere to show it, and whether it is
wanted there."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from snipux import log, setup_desktop
from snipux.i18n import tr
from snipux.app.tray.artwork import app_icon, build_recording_icon, build_replay_icon

# How often to look for a tray that was not there at startup. A panel
# can also be restarted at any time, so this never gives up; the check
# is one cached answer from Qt.
_TRAY_WATCH_MS = 3000

# How long an icon that is turned off stays up for one balloon.
_BALLOON_MS = 8000


class TrayIcon:
    """The icon is built whether or not there is a tray -- `showMessage()` is
    still a usable, if invisible, notification sink, and an icon or tooltip
    set on one nobody sees is harmless. Only `show()` is gated: stock Ubuntu
    GNOME shows no legacy tray icon without the AppIndicator extension, and
    calling it unconditionally left the app resident with no icon, no menu,
    and no way to quit it except pkill.
    """

    def __init__(self):
        self.available = QSystemTrayIcon.isSystemTrayAvailable()
        # The other half: Settings can turn the icon off on a desktop that
        # would show one. `shown` is the question anything putting a message
        # somewhere has to ask.
        self._wanted = setup_desktop.load_tray_toggles()["tray"]
        self._balloon_timer = QTimer()
        self._balloon_timer.setSingleShot(True)
        self._balloon_timer.setInterval(_BALLOON_MS)
        self._balloon_timer.timeout.connect(self._show_or_hide)

        icon = app_icon()
        # Set here, not left to whatever an individual window might set for
        # itself, so every window this process ever shows -- and the window
        # switcher/taskbar entry for it -- carries the real icon from the
        # moment the app has a QApplication at all.
        QApplication.instance().setWindowIcon(icon)
        self._hold(icon)
        self._recording = False
        self._buffering = False
        self.qt = QSystemTrayIcon(icon)
        self._on_balloon_click: Callable[[], None] | None = None
        self.qt.messageClicked.connect(self._balloon_clicked)

    def _hold(self, icon: QIcon) -> None:
        self._idle_artwork = icon
        self._recording_artwork = build_recording_icon(icon)
        self._replay_artwork = build_replay_icon(icon)

    def follow_accent(self) -> None:
        """The accent has changed, and the icon with it. A shortcut on the
        taskbar or in the Start menu keeps the one that is in its file."""
        icon = app_icon()
        QApplication.instance().setWindowIcon(icon)
        self._hold(icon)
        self.qt.setIcon(self._recording_artwork if self._recording else self._artwork_at_rest())

    @property
    def shown(self) -> bool:
        return self.available and self._wanted

    def set_menu(self, menu: QMenu) -> None:
        self.qt.setContextMenu(menu)

    def appear(self) -> None:
        """Show the icon, or wait for somewhere to show it."""
        if self.available:
            self._show_or_hide()
            return
        # Told once, on stdout, rather than left to be discovered by
        # `ps`/pkill: the keybinding (--snip) is still the way in with
        # no tray, but quitting needs a real answer now that there's no
        # Quit menu item visible to click.
        log.note(
            "No system tray detected -- Snipux will run without a tray "
            "icon or menu. It is still listening for snip requests "
            "(e.g. via `snipux --snip`, typically bound to a key); to "
            "quit it, run `snipux --quit`."
        )
        # Not the last word. Started at login, Snipux is up seconds
        # before the panel that hosts tray icons is, and asking only
        # once left it without an icon, a menu or a single notification
        # for the rest of the session -- every "Copied" and "Saved to"
        # went to a log nobody reads. So it keeps asking.
        self._watch = QTimer(self.qt)
        self._watch.setInterval(_TRAY_WATCH_MS)
        self._watch.timeout.connect(self._look_for_the_tray)
        self._watch.start()

    def apply_settings(self) -> None:
        self._wanted = setup_desktop.load_tray_toggles()["tray"]
        if self.available:
            self._show_or_hide()

    def show_message(self, title: str, message: str, icon=None) -> None:
        # Qt says a balloon was clicked, not which one.
        self._on_balloon_click = None
        if icon is None:
            self.qt.showMessage(title, message)
        else:
            self.qt.showMessage(title, message, icon)

    def on_balloon_click(self, then: Callable[[], None]) -> None:
        """What a click on the balloon now up does."""
        self._on_balloon_click = then

    def show_for_one_balloon(self, title: str, message: str) -> None:
        """Windows, with the icon turned off: a balloon can only hang from
        an icon, so it is put up for as long as the balloon is."""
        self.qt.show()
        self.show_message(title, message)
        self._balloon_timer.start()

    def show_recording(self) -> None:
        self._recording = True
        self.qt.setIcon(self._recording_artwork)

    def show_idle(self) -> None:
        self._recording = False
        self.qt.setIcon(self._artwork_at_rest())
        self.qt.setToolTip(self._tooltip_at_rest())

    def show_buffering(self, on: bool) -> None:
        """Instant replay is keeping the screen: said by the icon for as
        long as it does, under a recording's own dot while there is one."""
        self._buffering = on
        if not self._recording:
            self.qt.setIcon(self._artwork_at_rest())
            self.qt.setToolTip(self._tooltip_at_rest())

    @property
    def is_buffering(self) -> bool:
        return self._buffering

    def _artwork_at_rest(self) -> QIcon:
        return self._replay_artwork if self._buffering else self._idle_artwork

    def _tooltip_at_rest(self) -> str:
        return tr("Snipux: Instant replay is on") if self._buffering else ""

    def set_tooltip(self, text: str) -> None:
        self.qt.setToolTip(text)

    def _balloon_clicked(self) -> None:
        then, self._on_balloon_click = self._on_balloon_click, None
        if then is not None:
            then()

    def _look_for_the_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self._watch.stop()
        self.available = True
        self._show_or_hide()

    def _show_or_hide(self) -> None:
        if self.shown:
            self.qt.show()
        else:
            self.qt.hide()
