"""How long a card has left, which stands still while it is hovered."""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, Signal

# What leaving a card gives it at least, however little it had left.
LEAST_MS = 800
_FRAME_MS = 33


class Life(QObject):
    expired = Signal()
    # The share left has changed enough to draw.
    ticked = Signal()

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.total_ms = 0
        self._left_ms = 0
        self.held = False
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.expired)
        self._frames = QTimer(self)
        self._frames.setInterval(_FRAME_MS)
        self._frames.timeout.connect(self.ticked)

    def start(self, ms: int) -> None:
        self.total_ms = self._left_ms = ms
        if not self.held:
            self._run()

    def hold(self) -> None:
        if self.held:
            return
        self.held = True
        self._left_ms = self.left_ms()
        self.stop()

    def release(self) -> None:
        if not self.held:
            return
        self.held = False
        self._left_ms = max(self._left_ms, LEAST_MS)
        self._run()

    def stop(self) -> None:
        self.timer.stop()
        self._frames.stop()

    def left_ms(self) -> int:
        if not self.timer.isActive():
            return self._left_ms
        # A coarse timer can report more left than it was started with.
        return min(self._left_ms, self.timer.remainingTime())

    def share_left(self) -> float:
        return min(1.0, self.left_ms() / self.total_ms) if self.total_ms else 0.0

    def _run(self) -> None:
        self.timer.start(self._left_ms)
        self._frames.start()
