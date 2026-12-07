"""What is clicked and pressed while a recording is made, for the editor."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QPoint, QPointF, QRectF

from snipux import setup_desktop
from snipux.app.otherinput import OtherInput
from snipux.app.recorder.clock import RecordingClock
from snipux.app.screens import Screens
from snipux.recording.taps import Tap, session_taps


class TapWatch(QObject):
    def __init__(self, clock: RecordingClock, screens: Screens):
        super().__init__()
        self._clock = clock
        self._screens = screens
        self._input = OtherInput()
        self._input.clicked.connect(self._on_clicked)
        self._input.pressed.connect(self._on_pressed)
        self._rect = QRectF()
        self._clicks = self._keys = False
        self._taps: list[Tap] = []

    def start(self, rect: QRectF | None) -> None:
        """`rect` is what is recorded, logical and virtual-desktop, or None
        for all of it."""
        self._taps = []
        self._rect = QRectF(rect) if rect is not None else self._whole_desktop()
        self._clicks = setup_desktop.load_recording_clicks()
        self._keys = setup_desktop.load_recording_keys()
        if (self._clicks or self._keys) and not self._rect.isEmpty():
            self._input.start()

    def stop(self) -> None:
        self._input.stop()

    def keep(self, path: Path) -> None:
        """The recording they were made during is at `path`."""
        session_taps.keep(path, self._taps)
        self._taps = []

    def _whole_desktop(self) -> QRectF:
        whole = QRectF()
        for screen in self._screens.geometries():
            whole = whole.united(QRectF(screen))
        return whole

    def _on_clicked(self, at: QPoint) -> None:
        place = QPointF(at)
        if self._clicks and not self._clock.is_paused and self._rect.contains(place):
            within = place - self._rect.topLeft()
            self._taps.append(Tap(
                self._clock.elapsed,
                (within.x() / self._rect.width(), within.y() / self._rect.height()),
            ))

    def _on_pressed(self, keys: str) -> None:
        if self._keys and not self._clock.is_paused:
            self._taps.append(Tap(self._clock.elapsed, keys=keys))
