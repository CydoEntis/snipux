"""The trim's grab tabs."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPainter
from PySide6.QtWidgets import QWidget

from ...annotate.colours import rgba
from . import metrics as m

if TYPE_CHECKING:
    from .rail import TimelineRail


class RailHandle(QWidget):
    """One of the two trim grips.

    A child widget rather than something the rail paints and hit-tests
    itself, so it can carry its own `ew-resize` cursor and a hit area wider
    than the 8px tab.

    Every one of its mouse handlers hands the *global* position back to the
    rail. Deriving the fraction from a position local to this widget is the
    bug the handoff warns about: this widget is 14px wide, so every drag
    would resolve to 0 or 1 and the handle would teleport to whichever end
    it was nearest.
    """

    def __init__(self, kind: str, rail: TimelineRail):
        super().__init__(rail)
        self._kind = kind
        self._rail = rail
        self.setFixedWidth(m.TAB_HIT)
        self.setCursor(Qt.CursorShape.SizeHorCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    def tab_rect(self) -> QRectF:
        """In its own pixels: inside the range, against the edge it moves."""
        centre = self.width() / 2
        left = centre if self._kind == "in" else centre - m.TAB_W
        return QRectF(left, 0, m.TAB_W, self.height())

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        tab = self.tab_rect()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(m.LIME))
        painter.drawRoundedRect(tab, 3, 3)
        painter.setBrush(rgba(m.TAB_GRIP, 0.65))
        painter.drawRect(QRectF(tab.center().x() - 1, tab.center().y() - 8, 2, 16))
        painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._rail.begin_drag(self._kind, event.globalPosition())
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        self._rail.drag_to(event.globalPosition())
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._rail.end_drag()
        event.accept()
