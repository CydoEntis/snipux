"""The on/off toggle."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QAbstractButton

from . import palette
from .focus import KeyboardFocus, paint_ring

_TRACK_W, _TRACK_H, _KNOB = 40, 24, 18
_SIZE = QSize(48, 36)
_SLIDE_MS = 150


class Toggle(KeyboardFocus, QAbstractButton):
    """`changed` is the user flipping it; `set_value` says nothing."""

    changed = Signal(bool)

    def __init__(self, on: bool = False, name: str = ""):
        super().__init__()
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(_SIZE)
        self.setAccessibleName(name)
        self._slide = QVariantAnimation(self)
        self._slide.setDuration(_SLIDE_MS)
        self._slide.valueChanged.connect(self._moved)
        self._position = 0.0
        self.set_value(on)
        self.toggled.connect(self._start_slide)
        self.clicked.connect(self.changed)

    def value(self) -> bool:
        return self.isChecked()

    def set_value(self, on: bool) -> None:
        self.setChecked(on)
        self._slide.stop()
        self._position = float(on)
        self.update()

    def sizeHint(self) -> QSize:
        return _SIZE

    def _start_slide(self, on: bool) -> None:
        if not self.isVisible():
            self._moved(float(on))
            return
        self._slide.stop()
        self._slide.setStartValue(self._position)
        self._slide.setEndValue(float(on))
        self._slide.start()

    def _moved(self, position: float) -> None:
        self._position = position
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.keyboard_focus:
            paint_ring(painter, QRectF(0, 2, self.width(), self.height() - 4), 16)
        if not self.isEnabled():
            painter.setOpacity(palette.DISABLED_OPACITY)
        track = QRectF(
            (self.width() - _TRACK_W) / 2, (self.height() - _TRACK_H) / 2, _TRACK_W, _TRACK_H
        )
        on = self.isChecked()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(palette.accent() if on else palette.TOGGLE_OFF))
        painter.drawRoundedRect(track, _TRACK_H / 2, _TRACK_H / 2)
        margin = (_TRACK_H - _KNOB) / 2
        travel = _TRACK_W - _KNOB - 2 * margin
        painter.setBrush(QColor(palette.BG_INPUT if on else palette.TEXT))
        painter.drawEllipse(
            QRectF(track.x() + margin + travel * self._position, track.y() + margin, _KNOB, _KNOB)
        )
        painter.end()
