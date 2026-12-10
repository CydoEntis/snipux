"""Fill, line or snap: one click-through button for each."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QPushButton

from snipux import design

from .cycleglyphs import dash_glyph, fill_glyph, snap_glyph
from .cyclesteps import cycle_of

_GLYPHS = {"fill": fill_glyph, "dash": dash_glyph, "snap": snap_glyph}


class _CycleButton(QPushButton):
    """Fill, line or snap: one click-through button that shows the state it is in.

    A click moves on to the next state, the way the chooser's destination and
    delay do -- one behaviour to learn, and what took the popover from three
    rows to two. The glyph is the state; the tooltip names it, and what a
    click changes it to.
    """

    def __init__(self, kind: str, parent=None):
        super().__init__(parent)
        metric = design.tokens.BarMetric
        self.kind = kind
        self._state = cycle_of(kind)[0][0]
        self._hovered = False
        self.setFixedSize(metric.CYCLE_W, metric.CYCLE_H)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self.setFlat(True)
        self.setStyleSheet("QPushButton { border: none; background: transparent; }")

    @property
    def state(self) -> str:
        return self._state

    def set_state(self, state: str, tooltip: str) -> None:
        self._state = state
        self.setToolTip(tooltip)
        self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        metric = design.tokens.BarMetric
        rect = QRectF(self.rect())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(design.bar_color("CYCLE_HOVER_BG" if self._hovered else "CYCLE_BG"))
        painter.drawRoundedRect(rect, metric.CYCLE_RADIUS, metric.CYCLE_RADIUS)
        _GLYPHS[self.kind](painter, rect.center(), self._state)
        painter.end()
