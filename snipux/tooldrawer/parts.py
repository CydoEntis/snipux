"""What the drawer's groups are made of: its buttons, the line between two
groups, and its colours."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QAbstractButton, QWidget

from snipux.rail import icons, motion, style, tooltip
from snipux.shapes.fonts import text_font

from .model import Choice

ROW_H = 28
BUTTON_W = 28
RADIUS = 7
GLYPH = 18
ON = QColor("#f0f4fa")
OFF = QColor("#a0a6b0")
MUTED = QColor("#898e97")
READOUT = QColor("#b8bfca")
TRACK = QColor("#14161a")
_HOVER = QColor(255, 255, 255, 15)
_PRESS = QColor(255, 255, 255, 26)


class DrawerButton(QAbstractButton):
    """A glyph, or a word, that is lit (`set_on`) or not. Its hover comes and
    goes softly, and a press darkens it a touch more."""

    def __init__(self, choice: Choice, width: int = BUTTON_W, height: int = ROW_H, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(width, height)
        self.lit = False
        # Its own ground: a button with no highlight gliding behind it.
        self.ground: QColor | None = None
        self.ink: QColor | None = None
        self._hover = 0.0
        self._fade = QVariantAnimation(self)
        self._fade.setDuration(style.Metric.HOVER_MS + 40)
        self._fade.valueChanged.connect(self._set_hover)
        self.show_choice(choice)

    def show_choice(self, choice: Choice) -> None:
        self.choice = choice
        self.tip_text, self.tip_key = choice.label, choice.key
        self.setAccessibleName(choice.label)
        self.setEnabled(choice.enabled)
        self.update()

    def set_on(self, on: bool) -> None:
        if on != self.lit:
            self.lit = on
            self.update()

    def enterEvent(self, event) -> None:
        motion.run(self._fade, self._hover, 1.0)
        tooltip.schedule(self)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        motion.run(self._fade, self._hover, 0.0)
        tooltip.hide(self)
        super().leaveEvent(event)

    def hideEvent(self, event) -> None:
        tooltip.hide(self)
        super().hideEvent(event)

    def mousePressEvent(self, event) -> None:
        tooltip.hide(self)
        super().mousePressEvent(event)
        event.accept()

    def _set_hover(self, value: float) -> None:
        self._hover = float(value)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(style.Metric.DISABLED_OPACITY)
        rect = QRectF(self.rect())
        self._paint_ground(painter, rect)
        colour = self.ink or (ON if self.lit or self._hover > 0.5 else OFF)
        if self.choice.icon:
            side = GLYPH
            box = QRectF(rect.center().x() - side / 2, rect.center().y() - side / 2, side, side)
            icons.paint(
                painter, self.choice.icon, colour, box,
                weight=2.0 if self.choice.dash else 1.6,
                dash=self.choice.dash, fill=self.choice.fill,
            )
        if self.choice.text:
            painter.setPen(colour)
            painter.setFont(self.text_font())
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.choice.text)
        painter.end()

    def _paint_ground(self, painter: QPainter, rect: QRectF) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        if self.ground is not None:
            painter.setBrush(self.ground)
            painter.drawRoundedRect(rect, RADIUS, RADIUS)
        wash = QColor(_PRESS if self.isDown() else _HOVER)
        wash.setAlphaF(wash.alphaF() * (1.0 if self.isDown() else self._hover))
        painter.setBrush(wash)
        painter.drawRoundedRect(rect, RADIUS, RADIUS)

    def text_font(self) -> QFont:
        if self.choice.font:
            return text_font(self.choice.font, 13, bold=False)
        return style.font(13 if self.choice.bold else 12, 800 if self.choice.bold else 500)


class Divider(QWidget):
    """The thin line between two groups."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(13, ROW_H)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        line = QColor(255, 255, 255, 31)
        painter.fillRect(QRectF(6, (ROW_H - 18) / 2, 1, 18), line)
        painter.end()
