"""The editor window, and everything open in it."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImage, QImageReader

from snipux.app.notices import Notices
from snipux.app.openable import editor_for
from snipux.app.recents.saves import RecentSaves
from snipux.app.windows import present, release_closed
from snipux.i18n import tr
from snipux.webui import dress, undress

# Imported where they are used: the editors are a third of Snipux, and nothing
# needs them before the tray is up. `app.preloading` loads them once it is.
if TYPE_CHECKING:
    from snipux.editor import EditorWindow
    from snipux.player import PlayerWindow
    from snipux.review import ReviewWindow


class EditorWindows(QObject):
    """The one editor window, made the first time something needs it.

    Held: a parentless widget is fair game for the GC while it is on screen.
    Let go when it is closed, and the pictures in it with it.
    """

    exported = Signal(str)
    settingsWanted = Signal()
    settingSaved = Signal(str)

    def __init__(self, saves: RecentSaves, notices: Notices):
        super().__init__()
        self._saves = saves
        self._notices = notices
        self.window: EditorWindow | None = None

    def open(self) -> None:
        present(self._window())

    def show_page(self, page: ReviewWindow | PlayerWindow) -> None:
        """Show a screenshot or a recording beside whatever else is open:
        several snips in a row should leave several to go back to."""
        window = self._window()
        window.add(page)
        present(window)

    def open_player(self, path: Path) -> None:
        from snipux.player import PlayerWindow

        self._window()
        self.show_page(PlayerWindow(path))

    def open_path(self, path: Path) -> None:
        """`snipux PATH`, here or forwarded over the socket: a recording
        opens in the player, anything else in Edit.

        Routed in the resident rather than only in the launching process,
        because a forwarded request carries nothing but the path.

        A file already open is shown where it is: a second editor over the
        same file could save over what the first one did to it.
        """
        if not path.is_file():
            self._notices.warn(
                tr("Could not open {name}: there is no file there.", name=path.name)
            )
            return
        if self.window is not None and self.window.show_open(path):
            present(self.window)
        elif editor_for(path) == "video":
            self.open_player(path)
        else:
            self.open_image(path)

    def open_image(self, path: Path) -> None:
        """Open an image you already have, with the full toolbar.

        `QImageReader` (rather than `QImage(path)` directly) is what makes
        a bad path -- missing, unreadable, not an image Qt recognises --
        reported by name instead of opening an empty window; nothing else
        here promises a format list of its own to keep in step with Qt's.
        """
        from snipux.review import ReviewWindow

        # Before the picture is read: what draws the window is another
        # process, and starts meanwhile.
        is_new = self.window is None
        self._window()
        reader = QImageReader(str(path))
        image = reader.read()
        if image.isNull():
            if is_new:
                self.window.close()
            self._notices.warn(tr(
                "Could not open {name}: {reason}", name=path.name, reason=reader.errorString()
            ))
            return
        self.show_page(ReviewWindow(image, saved_path=path))

    def open_picture(self, image: QImage) -> None:
        """A picture that is in no file. A copy of it, because what it came
        from may still be handed out as it was."""
        from snipux.review import ReviewWindow

        self.show_page(ReviewWindow(image.copy(), saved_path=None))

    def open_unsaved(self, image: QImage) -> None:
        """A picture that is nowhere else at all, so closing it asks first."""
        from snipux.review import ReviewWindow

        page = ReviewWindow(image.copy(), saved_path=None)
        page.mark_unsaved()
        self.show_page(page)

    def follow_settings(self) -> None:
        """Something was changed in Settings."""
        if self.window is not None:
            self.window.follow_settings()

    def refresh_recent(self) -> None:
        if self.window is not None:
            self.window.refresh_recent()

    @property
    def reviews(self) -> list[ReviewWindow]:
        from snipux.review import ReviewWindow

        return self._open_pages(ReviewWindow)

    @property
    def players(self) -> list[PlayerWindow]:
        from snipux.player import PlayerWindow

        return self._open_pages(PlayerWindow)

    @property
    def is_exporting(self) -> bool:
        return any(player.is_exporting for player in self.players)

    def cancel_exports(self) -> None:
        for player in self.players:
            player.cancel_export()

    def _open_pages(self, kind: type) -> list:
        if self.window is None:
            return []
        return [page for page in self.window.pages if isinstance(page, kind)]

    def _window(self) -> EditorWindow:
        if self.window is None:
            from snipux.editor import EditorWindow

            window = EditorWindow(recent=self._saves.existing)
            dress(window, "editor", window_has_the_keys=True)
            window.exported.connect(self.exported)
            window.pageClosed.connect(release_closed)
            window.settingsWanted.connect(self.settingsWanted)
            window.settingSaved.connect(self.settingSaved)
            window.closed.connect(self._forget)
            self.window = window
        return self.window

    def _forget(self) -> None:
        undress(self.window)
        self.window = None
        release_closed()
