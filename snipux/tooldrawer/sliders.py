"""The drawer's sliders: how wide, with a preview of the stroke, and any
other named setting with its value after it."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from snipux.rail import motion, style

from . import parts
from .model import Slider, Width

_TRACK_H = 4
_KNOB = 14
_KNOB_GROWN = 1.2
_KNOB_COLOUR = QColor("#f0f4fa")
_EMPTY = QColor("#3a3f47")
_PREVIEW = 16
_PREVIEW_W = 14


class Track(QWidget):
    """A thin track filled in the accent up to a round knob, which grows a
    little while the pointer is on it. Wheel and drag both move it a step
    at a time."""

    valueChanged = Signal(int)
    sliderPressed = Signal()
    sliderReleased = Signal()

    def __init__(self, width: int, parent=None):
        super().__init__(parent)
        self.setFixedSize(width, parts.ROW_H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.low, self.high, self._value = 0, 100, 0
        self.down = False
        self._grown = 0.0
        self._grow = QVariantAnimation(self)
        self._grow.setDuration(140)
        self._grow.valueChanged.connect(self._set_grown)

    def value(self) -> int:
        return self._value

    def set_range(self, low: int, high: int) -> None:
        self.low, self.high = low, max(low + 1, high)
        self._value = max(self.low, min(self._value, self.high))
        self.update()

    def set_value(self, value: int, *, quietly: bool = True) -> None:
        value = max(self.low, min(int(value), self.high))
        if value == self._value:
            return
        self._value = value
        self.update()
        if not quietly:
            self.valueChanged.emit(value)

    def isSliderDown(self) -> bool:
        return self.down

    def _set_grown(self, value: float) -> None:
        self._grown = float(value)
        self.update()

    def enterEvent(self, event) -> None:
        motion.run(self._grow, self._grown, 1.0)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if not self.down:
            motion.run(self._grow, self._grown, 0.0)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self.down = True
        self.sliderPressed.emit()
        self._follow(event.position().x())
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self.down:
            self._follow(event.position().x())
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if self.down:
            self.down = False
            self.sliderReleased.emit()
            if not self.underMouse():
                motion.run(self._grow, self._grown, 0.0)
        event.accept()

    def wheelEvent(self, event) -> None:
        turned = event.angleDelta().y()
        if turned:
            self.set_value(self._value + (1 if turned > 0 else -1), quietly=False)
        event.accept()

    def _span(self) -> tuple[float, float]:
        inset = _KNOB / 2
        return inset, self.width() - inset

    def _follow(self, x: float) -> None:
        left, right = self._span()
        share = max(0.0, min(1.0, (x - left) / (right - left)))
        self.set_value(round(self.low + share * (self.high - self.low)), quietly=False)

    def knob_x(self) -> float:
        left, right = self._span()
        return left + (right - left) * (self._value - self.low) / (self.high - self.low)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        middle = self.height() / 2
        track = QRectF(0, middle - _TRACK_H / 2, self.width(), _TRACK_H)
        painter.setBrush(_EMPTY)
        painter.drawRoundedRect(track, _TRACK_H / 2, _TRACK_H / 2)
        knob = self.knob_x()
        painter.setBrush(style.colour("accent"))
        painter.drawRoundedRect(QRectF(0, track.top(), knob, _TRACK_H), _TRACK_H / 2, _TRACK_H / 2)
        radius = _KNOB / 2 * (1 + (_KNOB_GROWN - 1) * self._grown)
        painter.setBrush(QColor(0, 0, 0, 110))
        painter.drawEllipse(QPointF(knob, middle + 1), radius, radius)
        painter.setBrush(_KNOB_COLOUR)
        painter.drawEllipse(QPointF(knob, middle), radius, radius)
        painter.end()


class _Preview(QWidget):
    """The stroke as it will be drawn: in the colour in use, as thick as the
    width chosen, up to what fits."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(_PREVIEW, parts.ROW_H)
        self.colour = QColor("#ffffff")
        self.share = 0.5

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        thick = max(2.0, min(14.0, round(self.share * 14)))
        bar = QRectF((self.width() - _PREVIEW_W) / 2, (self.height() - thick) / 2, _PREVIEW_W, thick)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self.colour)
        painter.drawRoundedRect(bar, thick / 2, thick / 2)
        painter.end()


def _readout(width: int, parent: QWidget) -> QLabel:
    label = QLabel(parent)
    label.setFixedSize(width, parts.ROW_H)
    label.setFont(style.font(12, 400, mono=True))
    label.setStyleSheet(f"color: {parts.READOUT.name()}; background: transparent;")
    return label


class _SliderGroup(QWidget):
    """A track with its value after it. `picked` is (key, value)."""

    picked = Signal(str, object)

    def __init__(self, key: str, track_width: int, readout_width: int, parent=None):
        super().__init__(parent)
        self.key = key
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.setSpacing(6)
        self.track = Track(track_width, self)
        self.track.valueChanged.connect(lambda value: self.picked.emit(self.key, value))
        self.readout = _readout(readout_width, self)

    def fits(self, group) -> bool:
        return type(group) is self.kind and group.key == self.key


class WidthGroup(_SliderGroup):
    kind = Width

    def __init__(self, group: Width, parent=None):
        super().__init__(group.key, 64, 30, parent)
        self.preview = _Preview(self)
        self._row.addWidget(self.preview)
        self._row.addWidget(self.track)
        self._row.addWidget(self.readout)
        self.show_group(group)

    def show_group(self, group: Width) -> None:
        self.track.set_range(group.low, group.high)
        self.track.set_value(group.value)
        self.track.setAccessibleName(group.label)
        self.preview.colour = QColor(group.colour)
        self.preview.share = group.value / group.high
        self.preview.update()
        shown = group.value if group.shown is None else group.shown
        self.readout.setText(f"{shown}px")


class SliderGroup(_SliderGroup):
    kind = Slider

    def __init__(self, group: Slider, parent=None):
        super().__init__(group.key, 70, 34, parent)
        self.label = QLabel(parent=self)
        self.label.setFont(style.font(12, 400))
        self.label.setStyleSheet(f"color: {parts.MUTED.name()}; background: transparent;")
        self._row.addWidget(self.label)
        self._row.addWidget(self.track)
        self._row.addWidget(self.readout)
        self.show_group(group)

    def show_group(self, group: Slider) -> None:
        self.label.setText(group.label)
        self.track.set_range(group.low, group.high)
        self.track.set_value(group.value)
        self.track.setAccessibleName(group.label)
        self.readout.setText(f"{group.value}{group.unit}")
