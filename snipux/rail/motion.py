"""How the redesign's chrome comes and goes.

Only the picture moves: the widget is where it belongs, shown or hidden, from
the first instant, so nothing that asks about it has to wait. Child widgets
only -- Qt applies no graphics effect to a window.
"""

from __future__ import annotations

import ctypes
import os
import sys
from dataclasses import dataclass

from PySide6.QtCore import (
    QEasingCurve,
    QObject,
    QPoint,
    QPointF,
    QRectF,
    Qt,
    QVariantAnimation,
)
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QGraphicsEffect, QWidget

# Windows' "Animation effects", as `SystemParametersInfo` calls it.
_CLIENT_AREA_ANIMATION = 0x1042


def _are_wanted() -> bool:
    asked = os.environ.get("SNIPUX_REDUCED_MOTION", "")
    if asked:
        return asked == "0"
    if sys.platform != "win32":
        return True
    on = ctypes.c_int(1)
    ctypes.windll.user32.SystemParametersInfoW(_CLIENT_AREA_ANIMATION, 0, ctypes.byref(on), 0)
    return bool(on.value)


# False in the tests, which look at a widget the moment it is shown, and for
# whoever asks for less motion: of Windows, or with `SNIPUX_REDUCED_MOTION`,
# since Qt reads no such setting from the other desktops.
ENABLED = _are_wanted()


@dataclass(frozen=True)
class Motion:
    """Where something starts from, relative to where it lands: moved by
    (`dx`, `dy`) logical pixels, at `scale` about `origin` (shares of its
    width and height), and transparent."""

    ms: int
    dx: int = 0
    dy: int = 0
    scale: float = 1.0
    origin: tuple[float, float] = (0.5, 0.5)


DROP = Motion(120)                                          # the top bar: a fade
RISE = Motion(120)                                          # a rail: a fade
SLIDE = Motion(250, dx=16)                                  # the result card
MENU_UP = Motion(180, dy=10, scale=0.95, origin=(0.5, 1.0))  # a menu above
MENU_DOWN = Motion(180, dy=-10, scale=0.95, origin=(0.5, 0.0))


def run(animation: QVariantAnimation, start: float, end: float) -> None:
    """Animate a 0-1 value, or jump to `end` with motion off."""
    animation.stop()
    if not ENABLED:
        animation.valueChanged.emit(end)
        return
    animation.setStartValue(float(start))
    animation.setEndValue(float(end))
    animation.start()


def hold(widget: QWidget, motion: Motion) -> None:
    """Have `widget`, whose window is not on screen yet, painted as `appear`
    will start it. Otherwise that window's first frames show it in place, and
    it then vanishes to come in."""
    if ENABLED:
        widget.setGraphicsEffect(_Entrance(motion, widget))


def appear(widget: QWidget, motion: Motion) -> None:
    """Fade `widget`, just shown, into place."""
    if not ENABLED or not widget.isVisible() or widget.isWindow():
        return
    effect = widget.graphicsEffect()
    if not isinstance(effect, _Entrance):
        effect = _Entrance(motion, widget)
        widget.setGraphicsEffect(effect)
    effect.play(motion.ms)


def glide(widget: QWidget, to: QPoint, ms: int, *, gently: bool = False) -> None:
    """Move `widget`, on screen, to where it now belongs; `gently` where
    another is still on its way out of there. Told of another
    place on the way, it goes there from where it is."""
    running = widget.findChild(_Glide, options=Qt.FindChildOption.FindDirectChildrenOnly)
    if running is not None:
        if running.to == to:
            return
        running.end()
    if not ENABLED or not widget.isVisible():
        widget.move(to)
    elif widget.pos() != to:
        _Glide(widget, to, ms, gently)


def vanish(widget: QWidget, motion: Motion) -> None:
    """Hide `widget`, leaving a picture of it to fade back the way it came."""
    parent = widget.parentWidget()
    if ENABLED and widget.isVisible() and parent is not None:
        _Ghost(widget, motion)
    widget.hide()


def _eased(owner, ms: int) -> QVariantAnimation:
    animation = QVariantAnimation(owner)
    animation.setDuration(ms)
    animation.setStartValue(0.0)
    animation.setEndValue(1.0)
    curve = QEasingCurve(QEasingCurve.Type.BezierSpline)
    curve.addCubicBezierSegment(QPointF(0.2, 0.8), QPointF(0.2, 1.0), QPointF(1.0, 1.0))
    animation.setEasingCurve(curve)
    return animation


def _paint_at(painter: QPainter, motion: Motion, rect: QRectF, progress: float) -> None:
    """Set `painter` up to draw what belongs in `rect` as it is `progress` of
    the way in."""
    left = 1.0 - progress
    scale = 1.0 - (1.0 - motion.scale) * left
    anchor = QPointF(
        rect.left() + rect.width() * motion.origin[0],
        rect.top() + rect.height() * motion.origin[1],
    )
    painter.setOpacity(progress)
    painter.translate(anchor + QPointF(motion.dx * left, motion.dy * left))
    painter.scale(scale, scale)
    painter.translate(-anchor)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)


class _Glide(QObject):
    def __init__(self, widget: QWidget, to: QPoint, ms: int, gently: bool):
        super().__init__(widget)
        self.to = to
        self._start = widget.pos()
        self._animation = animation = _eased(self, ms)
        if gently:
            animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        animation.valueChanged.connect(self._step)
        animation.finished.connect(self.end)
        animation.start()

    def _step(self, progress: float) -> None:
        way = QPointF(self.to - self._start) * progress
        self.parent().move(self._start + way.toPoint())

    def end(self) -> None:
        self._animation.stop()
        self.setParent(None)
        self.deleteLater()


class _Entrance(QGraphicsEffect):
    def __init__(self, motion: Motion, widget: QWidget):
        super().__init__(widget)
        self._motion = motion
        self._progress = 0.0
        self._animation: QVariantAnimation | None = None

    def play(self, ms: int) -> None:
        """From the start, also where it had begun."""
        if self._animation is not None:
            self._animation.stop()
            self._animation.deleteLater()
        self.set_progress(0.0)
        self._animation = animation = _eased(self, ms)
        animation.valueChanged.connect(self.set_progress)
        animation.finished.connect(self.remove)
        animation.start()

    def set_progress(self, progress: float) -> None:
        self._progress = progress
        self.update()

    def remove(self) -> None:
        widget = self.parent()
        if widget is not None and widget.graphicsEffect() is self:
            widget.setGraphicsEffect(None)

    def boundingRectFor(self, rect: QRectF) -> QRectF:
        reach = max(abs(self._motion.dx), abs(self._motion.dy))
        return rect.adjusted(-reach, -reach, reach, reach)

    def draw(self, painter: QPainter) -> None:
        offset = QPoint()
        pixmap = self.sourcePixmap(
            Qt.CoordinateSystem.LogicalCoordinates, offset,
            QGraphicsEffect.PixmapPadMode.NoPad,
        )
        painter.save()
        _paint_at(painter, self._motion, self.sourceBoundingRect(), self._progress)
        painter.drawPixmap(offset, pixmap)
        painter.restore()


class _Ghost(QWidget):
    def __init__(self, widget: QWidget, motion: Motion):
        super().__init__(widget.parentWidget())
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        ratio = widget.devicePixelRatioF()
        self._image = QImage(widget.size() * ratio, QImage.Format.Format_ARGB32_Premultiplied)
        self._image.setDevicePixelRatio(ratio)
        self._image.fill(Qt.GlobalColor.transparent)
        # Not `grab()`, which fills in a background behind the round corners.
        widget.render(self._image, QPoint(), widget.rect(), QWidget.RenderFlag.DrawChildren)
        self._motion = motion
        self._progress = 1.0
        reach = max(abs(motion.dx), abs(motion.dy))
        self._at = QPoint(reach, reach)
        self.setGeometry(widget.geometry().adjusted(-reach, -reach, reach, reach))
        self.show()
        self.raise_()
        animation = _eased(self, motion.ms)
        animation.valueChanged.connect(self._step)
        animation.finished.connect(self.deleteLater)
        animation.start()

    def _step(self, value: float) -> None:
        self._progress = 1.0 - value
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        inset = self._at.x()
        rect = QRectF(self.rect()).adjusted(inset, inset, -inset, -inset)
        _paint_at(painter, self._motion, rect, self._progress)
        painter.drawImage(self._at, self._image)
        painter.end()

