"""The highlight behind the chosen one of a row of buttons, which glides to
the next one chosen rather than jumping."""

from __future__ import annotations

from PySide6.QtCore import QAbstractAnimation, QEasingCurve, QObject, QPointF, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from . import motion

GLIDE_MS = 260
# What it is painted in: the design's white at 16%.
COLOUR = QColor(255, 255, 255, 41)


class Pill(QObject):
    """Where the highlight is, in `owner`'s coordinates, which paints it
    (`paint`) under its buttons. None is no highlight."""

    def __init__(self, owner: QWidget, radius: float, ms: int = GLIDE_MS):
        super().__init__(owner)
        self._owner = owner
        self.radius = radius
        self._from: QRectF | None = None
        self._to: QRectF | None = None
        self._share = 1.0
        self._glide = QVariantAnimation(self)
        self._glide.setDuration(ms)
        curve = QEasingCurve(QEasingCurve.Type.BezierSpline)
        curve.addCubicBezierSegment(QPointF(0.2, 0.8), QPointF(0.2, 1.0), QPointF(1.0, 1.0))
        self._glide.setEasingCurve(curve)
        self._glide.valueChanged.connect(self._step)

    @property
    def target(self) -> QRectF | None:
        """Where it is going, or is."""
        return self._to

    @property
    def gliding(self) -> bool:
        return self._glide.state() == QAbstractAnimation.State.Running

    def move_to(self, rect: QRectF | None, *, glide: bool = True) -> None:
        """Glide to `rect` from where it is now; or appear there, from no
        highlight or with `glide` False."""
        if rect is not None and self._to is not None and rect == self._to:
            return
        self._from = self.current()
        self._to = None if rect is None else QRectF(rect)
        if not glide or self._from is None or self._to is None or not self._owner.isVisible():
            self._glide.stop()
            self._step(1.0)
            return
        motion.run(self._glide, 0.0, 1.0)

    def current(self) -> QRectF | None:
        """Where it is this instant."""
        if self._to is None:
            return None
        if self._from is None or self._share >= 1.0:
            return QRectF(self._to)
        share = self._share
        a, b = self._from, self._to
        return QRectF(
            a.x() + (b.x() - a.x()) * share,
            a.y() + (b.y() - a.y()) * share,
            a.width() + (b.width() - a.width()) * share,
            a.height() + (b.height() - a.height()) * share,
        )

    def _step(self, share: float) -> None:
        self._share = float(share)
        self._owner.update()

    def paint(self, painter: QPainter) -> None:
        rect = self.current()
        if rect is None:
            return
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(COLOUR)
        painter.drawRoundedRect(rect, self.radius, self.radius)
        painter.restore()
