"""The trim grips on the rail."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPainter
from PySide6.QtWidgets import QWidget

from ...design import tokens
from ...annotate.colours import rgba

if TYPE_CHECKING:
    from .rail import TimelineRail

_M = tokens.PlayerMetric
_C = tokens.PlayerColor


class RailHandle(QWidget):
    """One of the two trim grips.

    A child widget rather than something the rail paints and hit-tests
    itself, so it can carry its own `ew-resize` cursor and its own 14px hit
    area -- 8px of visible bar is not enough to grab.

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
        self.setFixedWidth(_M.HANDLE_HIT_W)
        self.setCursor(Qt.CursorShape.SizeHorCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        bar = QRectF(
            (self.width() - _M.HANDLE_W) / 2,
            (self.height() - _M.HANDLE_H) / 2,
            _M.HANDLE_W,
            _M.HANDLE_H,
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(_C.TRIM))
        painter.drawRoundedRect(bar, _M.HANDLE_RADIUS, _M.HANDLE_RADIUS)
        grip = QRectF(bar.center().x() - 1, bar.center().y() - 7, 2, 14)
        painter.setBrush(rgba(_C.HANDLE_GRIP, 0.5))
        painter.drawRect(grip)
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
