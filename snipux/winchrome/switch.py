"""The on/off switch."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QWidget

from ..design import tokens


class Switch(QAbstractButton):
    """The 34 x 19 toggle used throughout Settings.

    A checkbox with a stylesheet cannot reach this shape, and the design
    uses it in enough places -- After capture, Saving, Annotation, all four
    Tray & startup rows -- that painting it once is cheaper than fighting
    QCheckBox eight times.
    """

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(tokens.WinMetric.SWITCH_W, tokens.WinMetric.SWITCH_H)
        self._focus_shown = False

    def focusInEvent(self, event) -> None:
        # Reached with the keyboard, not clicked: a ring left behind by every
        # click says nothing.
        self._focus_shown = event.reason() != Qt.FocusReason.MouseFocusReason
        super().focusInEvent(event)

    def sizeHint(self) -> QSize:
        return QSize(tokens.WinMetric.SWITCH_W, tokens.WinMetric.SWITCH_H)

    def paintEvent(self, event) -> None:
        metric = tokens.WinMetric
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(0, 0, self.width(), self.height())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(
            QColor(tokens.Color.ACCENT if self.isChecked() else tokens.Win.TOGGLE_OFF)
        )
        painter.drawRoundedRect(track, self.height() / 2, self.height() / 2)

        knob = metric.SWITCH_KNOB
        x = (
            self.width() - metric.SWITCH_PAD - knob
            if self.isChecked()
            else metric.SWITCH_PAD
        )
        painter.setBrush(QColor(tokens.Win.TOGGLE_KNOB))
        painter.drawEllipse(QRectF(x, metric.SWITCH_PAD, knob, knob))
        if self.hasFocus() and self._focus_shown:
            # Two lines, so it reads on the accent track as well as the grey.
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for inset, colour in ((0.75, tokens.Win.FOCUS_RING), (2.25, tokens.Win.WINDOW_BG)):
                painter.setPen(QPen(QColor(colour), 1.5))
                ring = track.adjusted(inset, inset, -inset, -inset)
                painter.drawRoundedRect(ring, ring.height() / 2, ring.height() / 2)
        painter.end()
