"""What only the recording bar has: the dot and clock, the level meter and
the Stop square."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QFontMetricsF, QPainter
from PySide6.QtWidgets import QWidget

from snipux.rail import RailButton, motion, style

_DOT, _DOT_GAP = 9, 8
_PAD_LEFT, _PAD_RIGHT = 10, 8
_CLOCK_MIN_W = 44
_PULSE_MS, _PULSE_LOW = 1200, 0.35

BARS = 6
_BAR_W, _BAR_GAP = 3, 2
_BAR_MIN, _BAR_MAX = 4, 17
_BAR_FLAT = 3

_SQUARE = 11


class StatusClock(QWidget):
    """The pulsing red dot and the time. Amber and still while paused."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.text = ""
        self.paused = False
        self.opacity = 1.0
        self._pulse = QVariantAnimation(self)
        self._pulse.setDuration(_PULSE_MS)
        self._pulse.setLoopCount(-1)
        self._pulse.setStartValue(1.0)
        self._pulse.setKeyValueAt(0.5, _PULSE_LOW)
        self._pulse.setEndValue(1.0)
        self._pulse.valueChanged.connect(self._fade)

    def show_time(self, text: str, *, paused: bool) -> None:
        self.text, self.paused = text, paused
        if paused or not motion.ENABLED:
            self._pulse.stop()
            self.opacity = 1.0
        elif self._pulse.state() != QVariantAnimation.State.Running:
            self._pulse.start()
        self.updateGeometry()
        self.update()

    def stop_pulsing(self) -> None:
        self._pulse.stop()

    def dot_colour(self) -> QColor:
        return style.colour("paused" if self.paused else "stop")

    def sizeHint(self) -> QSize:
        words = QFontMetricsF(_clock_font()).horizontalAdvance(self.text)
        wide = _PAD_LEFT + _DOT + _DOT_GAP + max(_CLOCK_MIN_W, words) + _PAD_RIGHT
        return QSize(round(wide), style.Metric.BUTTON)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def _fade(self, opacity: float) -> None:
        self.opacity = opacity
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self.dot_colour())
        painter.setOpacity(self.opacity)
        painter.drawEllipse(QRectF(_PAD_LEFT, (self.height() - _DOT) / 2, _DOT, _DOT))
        painter.setOpacity(1.0)
        painter.setFont(_clock_font())
        painter.setPen(style.colour("icon_hover"))
        painter.drawText(
            QRectF(self.rect()).adjusted(_PAD_LEFT + _DOT + _DOT_GAP, 0, 0, 0),
            Qt.AlignmentFlag.AlignVCenter, self.text,
        )
        painter.end()


class LevelMeter(QWidget):
    """The last six readings of the microphone, oldest on the left. Grey and
    flat when there is nothing to read: no microphone, one that cannot be
    read, or a pause. It never moves on its own."""

    def __init__(self, parent=None):
        super().__init__(parent)
        # 0 to 1 each, or None for flat.
        self.levels: list[float] | None = None
        self.setFixedSize(BARS * _BAR_W + (BARS - 1) * _BAR_GAP, _BAR_MAX + 1)

    def set_levels(self, levels: list[float] | None) -> None:
        self.levels = None if levels is None else list(levels)[-BARS:]
        self.update()

    def bar_heights(self) -> list[float]:
        if self.levels is None:
            return [_BAR_FLAT] * BARS
        padded = [0.0] * (BARS - len(self.levels)) + self.levels
        return [_BAR_MIN + min(max(level, 0.0), 1.0) * (_BAR_MAX - _BAR_MIN) for level in padded]

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(style.colour("meter_off" if self.levels is None else "accent"))
        for index, tall in enumerate(self.bar_heights()):
            bar = QRectF(index * (_BAR_W + _BAR_GAP), (self.height() - tall) / 2, _BAR_W, tall)
            painter.drawRoundedRect(bar, 1.5, 1.5)
        painter.end()


class StopButton(RailButton):
    """A red button with a white square."""

    def __init__(self, tip: str, parent=None):
        super().__init__(tip=tip, tone="stop", width=style.Metric.BUTTON, parent=parent)

    def paint_content(self, painter: QPainter, rect: QRectF, colour: QColor) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colour)
        square = QRectF(0, 0, _SQUARE, _SQUARE)
        square.moveCenter(rect.center())
        painter.drawRoundedRect(square, 2, 2)


def _clock_font():
    return style.font(14, 500, mono=True)
