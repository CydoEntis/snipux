"""A saved replay, once it is in its folder: on Recent, in the record of
replays Snipux saved, and said -- on a card where one can be shown, and in a
notification with the same buttons where not."""

from __future__ import annotations

import datetime
from functools import partial
from pathlib import Path

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QImage

from snipux import history, platform, setup_desktop
from snipux.app.editors import EditorWindows
from snipux.app.notices import Notices
from snipux.app.recents.actions import EntryActions
from snipux.app.recents.saves import RecentSaves
from snipux.app.replay.card import ReplayCard
from snipux.app.replay.lengths import clock
from snipux.app.tray.artwork import load_app_icon
from snipux.history import Action
from snipux.history.poster import Posters
from snipux.i18n import tr

# How long a frame is waited for before the notification goes without one.
_FRAME_MS = 3000
_ICON_PX = 128


def remember_saved(path: Path, today: datetime.date | None = None) -> None:
    """Into the record that tidying goes by: only what is in it is ever
    deleted for being old."""
    saved = setup_desktop.load_saved_replays()
    saved[str(path)] = (today or datetime.date.today()).isoformat()
    setup_desktop.save_saved_replays(saved)


class ReplayLanding:
    def __init__(
        self,
        saves: RecentSaves,
        editors: EditorWindows,
        notices: Notices,
        card: ReplayCard,
        entries: EntryActions,
    ):
        self._saves = saves
        self._editors = editors
        self._notices = notices
        self._card = card
        self._entries = entries
        self._posters: Posters | None = None

    def land(self, path: Path, seconds: float, *, open_it: bool) -> None:
        remember_saved(path)
        self._saves.add(path)
        if open_it:
            self._editors.open_path(path)
            if self._card.available():
                self._card.show_opened(path)
            return
        length = clock(seconds)
        if self._card.available() and self._card.show_replay(path, length):
            return
        self._with_a_frame(path, partial(self._notify, path, length))

    def _with_a_frame(self, path: Path, then) -> None:
        """A frame of the recording, as its card has; the app's icon if none
        comes in time."""
        if self._posters is not None:
            self._posters.stop()
        self._posters = Posters()
        told = []

        def tell() -> None:
            if not told:
                told.append(True)
                then(history.saved_thumbnail(path) or _icon())

        self._posters.made.connect(tell)
        self._posters.make([path])
        QTimer.singleShot(_FRAME_MS, tell)

    def _notify(self, path: Path, length: str, picture: QImage) -> None:
        notification = platform.ActionNotification(
            tr("Replay saved"), f"{path.name} · {length}", picture,
            (
                (platform.CLICKED, tr("Edit")), ("edit", tr("Edit")),
                ("folder", tr("Show in folder")), ("delete", tr("Delete")),
            ),
        )
        plainly = tr("Replay saved to {folder}", folder=str(path.parent))
        self._notices.confirm_with_actions(
            notification, plainly, partial(self._act, path, picture)
        )

    def _act(self, path: Path, picture: QImage, key: str) -> None:
        if key in (platform.CLICKED, "edit"):
            self._editors.open_path(path)
        elif key == "folder":
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))
        elif key == "delete":
            self._delete(path, picture)

    def _delete(self, path: Path, picture: QImage) -> None:
        self._entries.do(Action.DELETE, path)
        notification = platform.ActionNotification(
            tr("Replay deleted"), path.name, picture, (("undo", tr("Undo")),)
        )
        self._notices.confirm_with_actions(
            notification, tr("Replay deleted"),
            lambda key: key == "undo" and self._entries.undo(),
        )


def _icon() -> QImage:
    return load_app_icon().pixmap(_ICON_PX, _ICON_PX).toImage()
