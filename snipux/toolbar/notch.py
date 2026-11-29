"""The corner of a slot that opens its menu."""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPainterPath
from PyQt6.QtWidgets import QWidget

from snipux import design


class _Notch(QWidget):
    """The corner of a slot that opens that slot's menu.

    It means one thing -- this slot has more -- so only a slot with more
    carries one: the two families, and the watermark, whose more is where
    the mark goes and how strongly. A child of the slot rather than a hit
    test inside it: a press on the notch is delivered here, and never also
    presses the slot underneath. On a family slot it opens the menu only
    once the slot's tool is armed; before that it arms it, as the rest of
    the slot does (`FloatingBar._on_slot_clicked`).

    It answers to more of the corner than the triangle covers (#77): the
    spec's 9px box was missed often enough that the menu seemed not to open
    at all. It stops short of the middle of the slot, so a click aimed at
    the glyph still reaches the slot.
    """

    clicked = pyqtSignal()

    def __init__(self, tooltip: str, parent: QWidget):
        super().__init__(parent)
        metric = design.tokens.BarMetric
        self.setFixedSize(metric.NOTCH, metric.NOTCH)
        corner = metric.BTN - metric.NOTCH
        self.move(corner, corner)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        # Qt's tooltip wake-up timer is driven by mouse moves over the
        # widget, not by the enter event alone.
        self.setMouseTracking(True)
        self.setToolTip(tooltip)
        self._lit = False

    def set_lit(self, lit: bool) -> None:
        """Follow the slot's own state: a lit slot's notch is lit with it."""
        self._lit = lit
        self.update()

    def mousePressEvent(self, event) -> None:
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        # Pressing and sliding off is how a user says no.
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self.clicked.emit()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        metric = design.tokens.BarMetric
        leg = metric.NOTCH_TRIANGLE
        # Where the spec's markup lands its triangle: flush right and centred
        # top to bottom in a NOTCH_BOX box NOTCH_INSET in from the slot's
        # corner, the right angle pointing into the corner. The hit area
        # around that box is bigger, and the triangle does not grow with it.
        right = float(self.width() - metric.NOTCH_INSET)
        bottom = self.height() - metric.NOTCH_INSET - (metric.NOTCH_BOX - leg) / 2
        path = QPainterPath()
        path.moveTo(right, bottom - leg)
        path.lineTo(right, bottom)
        path.lineTo(right - leg, bottom)
        path.closeSubpath()
        painter.fillPath(path, self._fill())
        painter.end()

    def _fill(self) -> QColor:
        return design.bar_color("NOTCH_ACTIVE" if self._lit else "NOTCH_IDLE")
