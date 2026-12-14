"""The drawer sliding out from behind its bar and back, fading as it goes.

It really moves, under the bar, so the bar hides the part not yet out and
its shadow goes with it. The fade is a graphics effect only while it moves:
the rest of the time that is the chrome's, to fade by while a tool works
under it.
"""

from __future__ import annotations

import shiboken6
from PySide6.QtCore import QEasingCurve, QObject, QPoint, QPointF, QVariantAnimation
from PySide6.QtWidgets import QGraphicsOpacityEffect, QWidget

from snipux.rail import motion

SLIDE_MS = 260


class Slide(QObject):
    def __init__(self, widget: QWidget):
        super().__init__(widget)
        self._widget = widget
        self._open_at = QPoint()
        self._offset = 0
        self.opening = False
        self._share = 0.0
        self._effect: QGraphicsOpacityEffect | None = None
        self._run = QVariantAnimation(self)
        self._run.setDuration(SLIDE_MS)
        curve = QEasingCurve(QEasingCurve.Type.BezierSpline)
        curve.addCubicBezierSegment(QPointF(0.2, 0.8), QPointF(0.2, 1.0), QPointF(1.0, 1.0))
        self._run.setEasingCurve(curve)
        self._run.valueChanged.connect(self._step)
        self._run.finished.connect(self._done)

    @property
    def is_open(self) -> bool:
        """Out, or on its way out."""
        return self.opening and not self._widget.isHidden()

    def place(self, open_at: QPoint, offset: int) -> None:
        """Where it is when out, and how far it moves to tuck away."""
        self._open_at, self._offset = QPoint(open_at), offset
        self._step(self._share)

    def open(self) -> None:
        widget = self._widget
        if self.opening and not widget.isHidden():
            return
        self.opening = True
        if widget.isHidden():
            self._share = 0.0
            self._step(0.0)
            widget.show()
        self._go(1.0)

    def close(self) -> None:
        if not self.opening:
            return
        self.opening = False
        if self._widget.isHidden():
            return
        self._go(0.0)

    def _go(self, end: float) -> None:
        if not motion.ENABLED:
            self._run.stop()
            self._step(end)
            self._done()
            return
        self._fade_while_moving()
        motion.run(self._run, self._share, end)

    def _fade_while_moving(self) -> None:
        widget = self._widget
        if not motion.ENABLED or widget.graphicsEffect() is not None:
            return
        self._effect = QGraphicsOpacityEffect(widget)
        self._effect.setOpacity(min(1.0, self._share * 1.3))
        widget.setGraphicsEffect(self._effect)

    def _step(self, share: float) -> None:
        self._share = float(share)
        tucked = round(self._offset * (1.0 - self._share))
        self._widget.move(self._open_at + QPoint(0, tucked))
        if self._effect is not None and not shiboken6.isValid(self._effect):
            # The chrome's own fade replaced it, and Qt deleted it with that.
            self._effect = None
        if self._effect is not None:
            # Seen sooner than it is out: the design's fade is the shorter.
            self._effect.setOpacity(min(1.0, self._share * 1.3))

    def _done(self) -> None:
        widget = self._widget
        if (self._effect is not None and shiboken6.isValid(self._effect)
                and widget.graphicsEffect() is self._effect):
            widget.setGraphicsEffect(None)
        self._effect = None
        if not self.opening:
            widget.hide()
