"""The line settling after it has been put up or pulled along."""

from __future__ import annotations

import math

from PyQt6.QtCore import QObject, QVariantAnimation, pyqtSignal

_MS = 1100
_SWINGS = 2.5


class Sway(QObject):
    """Swings out and dies down to nothing."""

    swung = pyqtSignal(float)       # degrees

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._degrees = 0.0
        self._animation = QVariantAnimation(self)
        self._animation.setDuration(_MS)
        self._animation.setStartValue(0.0)
        self._animation.setEndValue(1.0)
        self._animation.valueChanged.connect(self._on_value)

    def start(self, degrees: float) -> None:
        """Not while it is still swinging: a wheel turned in steps would hold
        it at the start of one swing."""
        if self._animation.state() == QVariantAnimation.State.Running:
            return
        self._degrees = degrees
        self._animation.start()

    def stop(self) -> None:
        self._animation.stop()

    def _on_value(self, along: float) -> None:
        left = (1 - along) ** 2
        self.swung.emit(self._degrees * left * math.cos(along * math.tau * _SWINGS))
