"""Cards dropping onto the line as it is put up, one after another."""

from __future__ import annotations

from PyQt6.QtCore import QEasingCurve, QObject, QVariantAnimation, pyqtSignal

_MS = 620               # for each to land
_BETWEEN_MS = 55        # before the next lets go
# The rest come down with the last of these: nobody waits for the thirtieth.
_IN_TURN = 10


class Dropping(QObject):
    moved = pyqtSignal()

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._curve = QEasingCurve(QEasingCurve.Type.OutBounce)
        whole = _MS + _IN_TURN * _BETWEEN_MS
        self._animation = QVariantAnimation(self)
        self._animation.setDuration(whole)
        self._animation.setStartValue(0.0)
        self._animation.setEndValue(float(whole))
        self._animation.valueChanged.connect(self._on_value)

    def start(self) -> None:
        self._animation.start()

    def stop(self) -> None:
        self._animation.stop()

    def is_running(self) -> bool:
        return self._animation.state() == QVariantAnimation.State.Running

    def up(self, place: int) -> float:
        """How far up the card at `place` still is: 1 is out of sight, 0 on
        the line."""
        if not self.is_running():
            return 0.0
        let_go = min(place, _IN_TURN) * _BETWEEN_MS
        along = (self._animation.currentTime() - let_go) / _MS
        return 1 - self._curve.valueForProgress(min(1.0, max(0.0, along)))

    def _on_value(self, _value: float) -> None:
        self.moved.emit()
