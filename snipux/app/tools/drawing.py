"""Drawing on the live screen, while it is up."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QRectF
from PySide6.QtGui import QCursor, QGuiApplication

from snipux.app.screens import Screens

if TYPE_CHECKING:
    from snipux.livedraw import LiveDrawing


class ScreenDrawing:
    def __init__(self, screens: Screens):
        self._screens = screens
        self.session: LiveDrawing | None = None

    @property
    def is_open(self) -> bool:
        return self.session is not None

    def start_or_stop(self) -> None:
        """Its shortcut pressed again puts it away, as Esc does."""
        if self.session is not None:
            self.close()
            return
        from snipux.livedraw import LiveDrawing
        from snipux.livedraw.session import screen_at

        monitors = self._screens.geometries()
        if not monitors:
            return
        self.session = LiveDrawing(monitors, _where_the_user_is(monitors))
        self.session.closed.connect(self._let_go)
        self.session.show(screen_at)

    def close(self) -> None:
        if self.session is not None:
            self.session.close()

    def _let_go(self) -> None:
        session, self.session = self.session, None
        if session is not None:
            session.deleteLater()


def _where_the_user_is(monitors: list[QRectF]) -> QRectF:
    """The monitor under the pointer, else the primary one. All in
    virtual-desktop logical pixels. On Wayland the pointer is only known
    while it is over a Snipux window, so this is often the primary."""
    pointer = QCursor.pos().toPointF()
    for monitor in monitors:
        if monitor.contains(pointer):
            return monitor
    primary = QGuiApplication.primaryScreen()
    if primary is not None and QRectF(primary.geometry()) in monitors:
        return QRectF(primary.geometry())
    return monitors[0]
