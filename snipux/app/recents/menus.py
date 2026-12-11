"""The tray's two lists of past things.

Each is a submenu inserted only while it has rows and removed outright when
it does not -- nothing greyed out, nothing shown for an empty list.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import QMenu

from snipux import history, output, setup_desktop
from snipux.app.recents.copies import RecentCopies, label
from snipux.app.recents.saves import RecentSaves
from snipux.app.tray.menu import TrayMenu
from snipux.design import tokens
from snipux.i18n import tr

_THUMBNAIL = 48
_WARMED = 12


def _menu_thumbnail(image: QImage) -> QIcon:
    return QIcon(QPixmap.fromImage(image.scaled(
        _THUMBNAIL,
        _THUMBNAIL,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )))


class RecentCopiesMenu:
    """Newest first; a click copies that entry again."""

    def __init__(self, tray_menu: TrayMenu, copies: RecentCopies):
        self._tray_menu = tray_menu
        self._copies = copies
        self.qt = QMenu(tr("Recent copies"))

    def rebuild(self) -> None:
        items = self._copies.live()[: tokens.TRAY_COPIES]
        self.qt.clear()
        for item in items:
            action = self.qt.addAction(label(item))
            if item.kind == "image":
                action.setIcon(_menu_thumbnail(item.value))
            action.triggered.connect(
                lambda checked=False, i=item: self._copies.recopy(i)
            )
        if items:
            self.qt.addSeparator()
            clear = self.qt.addAction(tr("Clear history"))
            clear.triggered.connect(output.clear_copy_history)

        if not items:
            if self._tray_menu.holds(self.qt):
                self._tray_menu.remove(self.qt)
        elif not self._tray_menu.holds(self.qt):
            self._tray_menu.insert(self.qt, self._tray_menu.editor_action)


class RecentSavesMenu(QObject):
    """Rebuilt when a capture lands and from the tray menu's `aboutToShow`.
    Not from that alone: whether GNOME's AppIndicator extension asks for the
    menu over D-Bus before opening it has not been confirmed, so a capture
    landing is the rebuild that can be counted on.
    """

    rebuilt = Signal()

    def __init__(self, tray_menu: TrayMenu, saves: RecentSaves, copies_menu: RecentCopiesMenu):
        super().__init__()
        self._tray_menu = tray_menu
        self._saves = saves
        self._copies_menu = copies_menu
        self.qt = QMenu(tr("Recent saves"))

    def rebuild(self, *, thumbnails: bool = True) -> None:
        """`thumbnails` is False for the one build made while starting up --
        see `warm_thumbnails`."""
        listed = self._saves.prune()[: tokens.TRAY_SAVES]
        if not setup_desktop.load_tray_toggles()["recent"]:
            # Off in Settings. The list itself is kept: the clothesline, the
            # stack and the editor show it too.
            listed = []

        self.qt.clear()
        for path in listed:
            action = self.qt.addAction(path.name)
            thumbnail = history.saved_thumbnail(path) if thumbnails else None
            if thumbnail is not None:
                action.setIcon(_menu_thumbnail(thumbnail))
            action.triggered.connect(
                lambda checked=False, p=path: self._saves.open(p)
            )
        self._show_or_hide(bool(listed))
        self.rebuilt.emit()

    def warm_thumbnails(self) -> None:
        """Make the rows' pictures off the UI thread, then put them on the
        rows. Called once by the process that becomes resident, after the
        tray icon is up. The rebuild that follows is not left to the menu's
        `aboutToShow`, which GNOME's indicator may never send."""
        # The menu's rows and the newest few of Recents; the rest are read as
        # Recents shows them.
        warmup = history.ThumbnailWarmup(self._saves.existing()[:_WARMED])
        warmup.finished.connect(self.rebuild)
        # Held: the signal is delivered through this object.
        self._thumbnail_warmup = warmup
        warmup.start()

    def _show_or_hide(self, has_rows: bool) -> None:
        if not has_rows:
            if self._tray_menu.holds(self.qt):
                self._tray_menu.remove(self.qt)
            return
        if self._tray_menu.holds(self.qt):
            return
        # Right above Recent copies when that is showing, so the two
        # lists of past things sit together under Snip.
        above = self._tray_menu.editor_action
        if self._tray_menu.holds(self._copies_menu.qt):
            above = self._copies_menu.qt.menuAction()
        self._tray_menu.insert(self.qt, above)
