"""Freezing the screen for a tool."""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from PySide6.QtCore import QRectF

from snipux.app.notices import Notices
from snipux.app.screens import Screens
from snipux.capture import BackendRegistry, CaptureError, Frame, detect_session_type
from snipux.i18n import tr

if TYPE_CHECKING:
    from snipux.frozen import FrozenDesk, FrozenWindow


class ToolScreen:
    """The one frozen screen there is, while there is one: a second on top of
    it would be a picture of the first."""

    def __init__(self, registry: BackendRegistry, screens: Screens, notices: Notices):
        self._registry = registry
        self._screens = screens
        self._notices = notices
        self.desk: FrozenDesk | None = None

    @property
    def is_open(self) -> bool:
        return self.desk is not None

    def open(
        self, build: Callable[[Frame, list[QRectF]], FrozenWindow]
    ) -> FrozenDesk | None:
        """None where the screen could not be grabbed, which is said."""
        from snipux.frozen import FrozenDesk

        self.close()
        try:
            frame = self._registry.capture()
        except CaptureError as exc:
            self._notices.notify(str(exc), title=tr("The screen could not be read"), warning=True)
            return None
        self.desk = FrozenDesk(
            frame, self._screens.geometries(),
            wayland=detect_session_type() == "wayland", build=build,
        )
        self.desk.closed.connect(self._let_go)
        self.desk.show()
        return self.desk

    def close(self) -> None:
        if self.desk is not None:
            self.desk.close()

    def _let_go(self) -> None:
        desk, self.desk = self.desk, None
        if desk is not None:
            desk.release()
            desk.deleteLater()
