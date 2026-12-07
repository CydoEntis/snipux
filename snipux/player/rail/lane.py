"""The lane under the rail: when each mark shows."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF

from ...design import tokens
from .layout import RailLayout

_M = tokens.PlayerMetric

Span = tuple[float, float]


class MarkLane:
    def __init__(self, layout: RailLayout):
        self._layout = layout
        # The selected mark's time, and the others'.
        self.selected: Span | None = None
        self.others: list[Span] = []
        # Seconds between the press and the start of the bar it is dragging.
        self._held = 0.0

    def set_spans(self, others: list[Span], selected: Span | None) -> None:
        self.others, self.selected = others, selected

    def bar(self, span: Span) -> QRectF:
        layout = self._layout
        left, right = layout.x_for(span[0]), layout.x_for(span[1])
        top = layout.bottom + (_M.LANE_H - _M.LANE_BAR_H) / 2
        # Never so thin that there is no seeing it.
        return QRectF(left, top, max(3.0, right - left), _M.LANE_BAR_H)

    def grip_at(self, pos: QPointF) -> str | None:
        """What a press at `pos` takes hold of."""
        layout = self._layout
        if not layout.has_lane or self.selected is None or pos.y() < layout.bottom:
            return None
        bar = self.bar(self.selected)
        to_left, to_right = abs(pos.x() - bar.left()), abs(pos.x() - bar.right())
        if min(to_left, to_right) <= _M.LANE_GRAB:
            return "span-in" if to_left < to_right else "span-out"
        return "span" if bar.left() < pos.x() < bar.right() else None

    def hold(self, pos: QPointF) -> None:
        """Held where it was pressed: a click on the bar moves nothing."""
        self._held = self._layout.time_at(pos.x()) - self.selected[0]

    def drag(self, grip: str, seconds: float) -> float:
        """The time the drag is of, now."""
        start, end = self.selected
        length, duration = end - start, self._layout.state.duration
        if grip == "span-in":
            start = shown = max(0.0, min(seconds, end - _M.MIN_SPAN_S))
        elif grip == "span-out":
            end = shown = min(duration, max(seconds, start + _M.MIN_SPAN_S))
        else:
            start = shown = max(0.0, min(seconds - self._held, duration - length))
            end = start + length
        self.selected = (start, end)
        return shown
