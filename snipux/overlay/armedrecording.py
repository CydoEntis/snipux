"""A recording, from its region being chosen to the recorder taking over.

The window stays up meanwhile, unlike after any other capture: the region
can still be reframed, and the handles that do it are this window's. Nothing
is being filmed yet. `app` starts the recorder, and closes this window
the moment a frozen frame would start being filmed instead.
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QElapsedTimer, QEventLoop, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QWidget

from snipux.overlay.part import OverlayPart


class ArmedRecording(OverlayPart):
    _RECORDING_HANDOFF_MS = 34

    def __init__(
        self,
        window,
        on_requested: Callable[[QRectF | None, str, str], bool | None] | None,
        on_start: Callable[[], None] | None,
        on_reframed: Callable[[QRectF], None] | None,
        on_reselect: Callable[[], None] | None = None,
    ):
        super().__init__(window)
        # With the absolute rect, the delay and the destination. False when
        # `app` refuses the recording; anything else is taken as armed.
        self.on_requested = on_requested
        self.on_start = on_start
        # With the absolute rect, so the recording bar can follow it.
        self.on_reframed = on_reframed
        # `app` drops what it armed; the overlay stays up.
        self.on_reselect = on_reselect
        # From a region being committed until the backend starts.
        self.armed = False
        # The record rail `app` has put on this window, while it is up.
        self.rail = None
        # None until the chrome fades, so closing this monitor-sized surface
        # cannot look like a full-screen flash.
        self.handoff_progress: float | None = None

    def arm(self, rect: QRect | QRectF) -> None:
        """Ask for a recording of `rect` (window-local). Full screen is a
        region like any other here: one monitor, never the recorder's own
        whole desktop."""
        window = self.window
        if self.armed:
            # A fresh region dragged out over an armed one is the same
            # recording, moved: `reframed` has told `app` already, and asking
            # again was refused as a second recording.
            window.choosing.sync()
            return
        self.armed = True
        window.bar_host.sync()
        window.choosing.sync()
        if self.on_requested is None:
            return
        armed = self.on_requested(
            window.desk.to_absolute_rect(rect), window.delayed.delay, window.outcome
        )
        if armed is False:
            # Refused, and app has said why: no recorder here, or one
            # already running. Armed with no recording bar coming, this
            # window showed a selection and nothing to do with it -- no
            # toolbar, no chooser, and an Esc that closed the snip.
            self.armed = False
            window.choosing.sync()

    def stand_down(self) -> None:
        """Give the recording up and stay on the overlay."""
        if not self.armed:
            return
        self.armed = False
        if self.on_reselect is not None:
            self.on_reselect()

    @property
    def counting(self) -> bool:
        return self.rail is not None and self.rail.state() == self.rail.COUNTING

    def stop_count(self) -> None:
        """Back from the countdown to the rail, with nothing recorded."""
        if self.rail is not None:
            self.rail.stop_count()

    def reframed(self, rect: QRect | QRectF) -> None:
        if self.armed and self.on_reframed is not None:
            self.on_reframed(self.window.desk.to_absolute_rect(rect))

    def start(self) -> None:
        if self.on_start is not None:
            self.on_start()

    def key(self, event: QKeyEvent) -> bool:
        """The record rail's own keys, while a recording is armed."""
        if not self.armed or self.rail is None:
            return False
        chord = (
            Qt.KeyboardModifier.ControlModifier
            | Qt.KeyboardModifier.AltModifier
            | Qt.KeyboardModifier.MetaModifier
        )
        if event.modifiers() & chord:
            return False
        return self.rail.key(event.key())

    def prepare_handoff(self) -> None:
        """Fade the overlay's chrome before recording removes the surface.

        The frozen pixels stay opaque throughout. By the time the Wayland
        surface closes, its last committed frame is the same clean desktop
        revealed beneath it, instead of a dimmed selection disappearing
        across a whole monitor at once.
        """
        window = self.window
        window.session.hide_others()
        for child in window.findChildren(
            QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly
        ):
            child.hide()
        elapsed = QElapsedTimer()
        elapsed.start()
        loop = QEventLoop()
        timer = QTimer()
        timer.setInterval(8)
        final_frame_committed = False

        def advance() -> None:
            nonlocal final_frame_committed
            if final_frame_committed:
                timer.stop()
                loop.quit()
                return
            self.handoff_progress = min(1.0, elapsed.elapsed() / self._RECORDING_HANDOFF_MS)
            window.repaint()
            # Leave the clean backing-store commit alive for one refresh
            # interval before close() withdraws the surface.
            final_frame_committed = self.handoff_progress >= 1.0

        timer.timeout.connect(advance)
        advance()
        timer.start()
        loop.exec(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
