"""The stretches played faster, on the rail: where each is, and its label."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QFontMetrics

from ...design import tokens
from ...winchrome import mono_font
from ..speed import Stretch
from .layout import RailLayout

_M = tokens.PlayerMetric


def label_font():
    return mono_font(9.5, 600)


def label_text(stretch: Stretch) -> str:
    return f"{stretch.times}×"


class RailStretches:
    def __init__(self, layout: RailLayout):
        self._layout = layout
        # Where a stretch that is not finished yet starts, in source time.
        self.pending: float | None = None

    def rect(self, start: float, end: float) -> QRectF:
        layout = self._layout
        left, right = layout.x_for(start), layout.x_for(end)
        return QRectF(left, _M.RULER_H, right - left, layout.bottom - _M.RULER_H)

    def label_rect(self, stretch: Stretch) -> QRectF:
        """At the bottom of it, clear of a cut's × at the top. As wide as
        its words, even over a stretch narrower than that."""
        width = QFontMetrics(label_font()).horizontalAdvance(label_text(stretch)) + 10
        height = _M.SPEED_LABEL_H
        rect = QRectF(0, 0, width, height)
        bottom = self._layout.bottom - 4
        rect.moveCenter(
            QPointF(self.rect(stretch.start, stretch.end).center().x(), bottom - height / 2)
        )
        rect.moveLeft(max(2.0, min(rect.left(), self._layout.width - width - 2)))
        return rect

    def label_at(self, pos: QPointF) -> int | None:
        """Which stretch's label a press at `pos` is on."""
        for index, stretch in enumerate(self._layout.state.stretches):
            if self.label_rect(stretch).contains(pos):
                return index
        return None
