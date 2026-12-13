"""The line moving along to somewhere, rather than jumping there."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QObject, QPointF, QVariantAnimation, Signal

from .metrics import GLIDE_MS

# Short, so a touchpad's stream of small moves feels held rather than late.
_FOLLOW_MS = 140


class Glide(QObject):
    moved = Signal()

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.at = 0.0
        self._settling = QEasingCurve(QEasingCurve.Type.BezierSpline)
        self._settling.addCubicBezierSegment(
            QPointF(0.2, 0.8), QPointF(0.2, 1.0), QPointF(1.0, 1.0)
        )
        self._following = QEasingCurve(QEasingCurve.Type.OutCubic)
        self._animation = QVariantAnimation(self)
        self._animation.valueChanged.connect(self._on_value)

    def to(self, there: float) -> None:
        """Somewhere it will stay."""
        self._run(there, GLIDE_MS, self._settling)

    def follow(self, there: float) -> None:
        """Somewhere a wheel or touchpad has it headed, which the next turn
        will move on from."""
        self._run(there, _FOLLOW_MS, self._following)

    def jump(self, there: float) -> None:
        self._animation.stop()
        self.at = there
        self.moved.emit()

    def _run(self, there: float, ms: int, curve: QEasingCurve) -> None:
        self._animation.stop()
        if there == self.at:
            return
        self._animation.setDuration(ms)
        self._animation.setEasingCurve(curve)
        self._animation.setStartValue(float(self.at))
        self._animation.setEndValue(float(there))
        self._animation.start()

    def _on_value(self, at: float) -> None:
        self.at = at
        self.moved.emit()
