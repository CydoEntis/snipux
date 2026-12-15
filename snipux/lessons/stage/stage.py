"""The widget a step's picture plays in: a clock going round and round, and
the scene scaled to fit."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, QVariantAnimation, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from snipux.design import tokens

from ..model import Scene
from .desk import SCENE
from .pointer import span
from .scenes import SceneView, view_of

LOOP_MS = 4800
_RADIUS = 12


class Stage(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.view: SceneView | None = None
        self.time = 0.0
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._clock = QVariantAnimation(self)
        self._clock.setStartValue(0.0)
        self._clock.setEndValue(1.0)
        self._clock.setDuration(LOOP_MS)
        self._clock.setLoopCount(-1)
        self._clock.valueChanged.connect(self.set_time)

    def sizeHint(self) -> QSize:
        return SCENE.toSize()

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return round(width * SCENE.height() / SCENE.width())

    def show_scene(self, scene: Scene) -> None:
        """Play `scene` from its start."""
        self.view = view_of(scene)
        self.set_time(0.0)
        if self.isVisible():
            self._clock.stop()
            self._clock.start()

    def set_time(self, t: float) -> None:
        self.time = float(t)
        self.update()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._clock.start()

    def hideEvent(self, event) -> None:
        self._clock.stop()
        super().hideEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        outline = QPainterPath()
        bounds = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        outline.addRoundedRect(bounds, _RADIUS, _RADIUS)
        painter.fillPath(outline, QColor(tokens.Win.CHROME_BG))
        if self.view is not None:
            painter.save()
            painter.setClipPath(outline)
            self._paint_scene(painter)
            painter.restore()
        painter.setPen(QPen(QColor(tokens.Win.SEPARATOR), 1))
        painter.drawPath(outline)
        painter.end()

    def _paint_scene(self, painter: QPainter) -> None:
        scale = min(self.width() / SCENE.width(), self.height() / SCENE.height())
        painter.translate(
            (self.width() - SCENE.width() * scale) / 2, (self.height() - SCENE.height() * scale) / 2
        )
        painter.scale(scale, scale)
        t = self.time
        # In from black and out to it, so the loop's restart is not a jump.
        painter.setOpacity(span(t, 0.0, 0.04) * (1 - span(t, 0.95, 1.0)))
        painter.setClipRect(QRectF(0, 0, SCENE.width(), SCENE.height()), Qt.ClipOperation.IntersectClip)
        self.view.paint(painter, t)
