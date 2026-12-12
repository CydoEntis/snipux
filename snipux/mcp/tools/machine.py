"""What the tools reach this computer through: the same platform seam,
capture registry, window geometry and recorder registry the app uses. Built on
first use, so a server asked only for `tools/list` starts no backend."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QEventLoop, QRectF, QTimer

from snipux import platform
from snipux.capture import BackendRegistry, CaptureError, Frame
from snipux.platform import UnimplementedPlatformError
from snipux.recording import RecorderRegistry

from ..toolbox import ToolError


def wait_with_events(seconds: float) -> None:
    """Let `seconds` pass with the event loop running: a recorder made of
    Qt objects (Windows') goes on recording only while it does."""
    loop = QEventLoop()
    QTimer.singleShot(round(seconds * 1000), loop.quit)
    loop.exec()


class Machine:
    """Every argument stands in for the real thing, for the tests."""

    def __init__(
        self,
        system=None,
        capture_registry: BackendRegistry | None = None,
        geometry=None,
        recorder_registry: RecorderRegistry | None = None,
        wait: Callable[[float], None] = wait_with_events,
    ):
        self.system = system if system is not None else platform.current
        self._capture_registry = capture_registry
        self._geometry = geometry
        self._recorder_registry = recorder_registry
        self.wait = wait

    def capture(self) -> Frame:
        """The whole virtual desktop, in one grab."""
        if self._capture_registry is None:
            self._capture_registry = self.system.build_capture_registry()
        try:
            return self._capture_registry.capture()
        except CaptureError as exc:
            raise ToolError(f"The screen could not be captured: {exc}") from exc

    def windows(self) -> list[tuple[str, QRectF]] | None:
        """`(title, rect)` of every window on screen, topmost first where the
        platform knows the order, rects logical and virtual-desktop. None when
        this desktop does not let one program see another's windows."""
        if self._geometry is None:
            # The app's own choice of provider, so both see the same windows.
            from snipux.app.registries import build_default_geometry_provider

            self._geometry = build_default_geometry_provider()
        listing = getattr(self._geometry, "list_windows", None)
        if listing is None or not self._geometry.is_available():
            return None
        return listing()

    def recorders(self) -> RecorderRegistry:
        if self._recorder_registry is None:
            try:
                self._recorder_registry = self.system.build_recording_registry()
            except UnimplementedPlatformError as exc:
                raise ToolError(f"Snipux cannot record the screen here: {exc}") from exc
        return self._recorder_registry
