"""The line moving along to somewhere, rather than jumping there."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QObject, QPointF, QVariantAnimation, Signal

from .metrics import GLIDE_MS


class Glide(QObject):
    moved = Signal()

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.at = 0.0
        curve = QEasingCurve(QEasingCurve.Type.BezierSpline)
        curve.addCubicBezierSegment(QPointF(0.2, 0.8), QPointF(0.2, 1.0), QPointF(1.0, 1.0))
        self._animation = QVariantAnimation(self)
        self._animation.setDuration(GLIDE_MS)
        self._animation.setEasingCurve(curve)
        self._animation.valueChanged.connect(self._on_value)

    def to(self, there: float) -> None:
        self._animation.stop()
        if there == self.at:
            return
        self._animation.setStartValue(float(self.at))
        self._animation.setEndValue(float(there))
        self._animation.start()

    def jump(self, there: float) -> None:
        self._animation.stop()
        self.at = there
        self.moved.emit()

    def _on_value(self, at: float) -> None:
        self.at = at
        self.moved.emit()
