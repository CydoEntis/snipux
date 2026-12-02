"""Every window of the frozen screen, opened and closed as one."""

from __future__ import annotations

from typing import Callable

from PyQt6.QtCore import QObject, QRectF, pyqtSignal

from snipux.capture import Frame
from snipux.overlay import monitors
from snipux.overlay.opening import primary_geometry, wants_a_window_per_screen

from .window import FrozenWindow


class FrozenDesk(QObject):
    closed = pyqtSignal()

    def __init__(
        self,
        frame: Frame,
        geometries: list[QRectF],
        *,
        wayland: bool,
        build: Callable[[Frame, list[QRectF]], FrozenWindow],
    ):
        """`build` makes the tool's window over a frame, on some monitors."""
        super().__init__()
        self._primary = primary_geometry(frame, geometries)
        self._wayland = wayland
        self._closing = False
        if wants_a_window_per_screen(frame, geometries, wayland):
            self.windows = [build(frame.crop(each), geometries) for each in geometries]
        else:
            self.windows = [build(frame, geometries)]
        for window in self.windows:
            window.finished.connect(self.close)

    def show(self) -> None:
        """The one the user is at last, so that it has the keyboard."""
        for window in sorted(self.windows, key=self._is_where_the_user_is):
            window.showing.show_on(self._screen_for(window))

    def say(self, text: str) -> None:
        for window in self.windows:
            window.say(text)

    def close(self) -> None:
        if self._closing:
            return
        self._closing = True
        for window in self.windows:
            window.close()
        self.closed.emit()

    def release(self) -> None:
        """Let Qt have the windows: nothing is to be asked of them again."""
        for window in self.windows:
            window.deleteLater()
        self.windows = []

    def _is_where_the_user_is(self, window: FrozenWindow) -> bool:
        return window.desk.span == self._primary

    def _screen_for(self, window: FrozenWindow):
        if len(self.windows) > 1:
            return monitors.screen_for_geometry(window.desk.span)
        return monitors.screen_for_geometry(self._primary) if self._wayland else None
