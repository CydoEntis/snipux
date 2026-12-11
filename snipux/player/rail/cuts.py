"""The cuts on the rail: their edges, and the button that brings each back."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF

from ...design import tokens
from .layout import RailLayout

_M = tokens.PlayerMetric

Cut = tuple[float, float]


class RailCuts:
    def __init__(self, layout: RailLayout):
        self._layout = layout
        # Where a cut that is not finished yet starts.
        self.pending: float | None = None

    def rect(self, cut: Cut) -> QRectF:
        layout = self._layout
        left, right = layout.x_for(cut[0]), layout.x_for(cut[1])
        return QRectF(left, _M.RULER_H, right - left, layout.bottom - _M.RULER_H)

    def restore_rect(self, cut: Cut) -> QRectF:
        rect = QRectF(0, 0, _M.CUT_RESTORE_D, _M.CUT_RESTORE_D)
        rect.moveCenter(QPointF(self.rect(cut).center().x(), _M.RULER_H + 14))
        # A cut narrower than it, at either end of the rail.
        rect.moveLeft(max(2.0, min(rect.left(), self._layout.width - rect.width() - 2)))
        return rect

    def grip_at(self, pos: QPointF) -> tuple[str, int] | None:
        """What a press at `pos` takes hold of, and of which cut."""
        if not _M.RULER_H <= pos.y() < self._layout.bottom:
            return None
        cuts = self._layout.state.cuts
        for index, cut in enumerate(cuts):
            if self.restore_rect(cut).contains(pos):
                return "restore", index
        for index, cut in enumerate(cuts):
            rect = self.rect(cut)
            to_left, to_right = abs(pos.x() - rect.left()), abs(pos.x() - rect.right())
            if min(to_left, to_right) <= _M.CUT_GRAB:
                return ("cut-in" if to_left < to_right else "cut-out"), index
        return None

    def restore(self, index: int) -> None:
        del self._layout.state.cuts[index]

    def drag(self, grip: str, index: int, seconds: float) -> float | None:
        """Where that edge of the cut is now, or None where it stayed: moving
        it would leave next to nothing of the recording."""
        state = self._layout.state
        frame = 1 / state.fps
        # To a frame, so that what is left out is a whole number of them.
        seconds = round(seconds * state.fps) / state.fps
        start, end = before = state.cuts[index]
        if grip == "cut-in":
            floor = state.cuts[index - 1][1] + frame if index else 0.0
            start = shown = max(floor, min(seconds, end - frame))
        else:
            after = state.cuts[index + 1:index + 2]
            ceiling = after[0][0] - frame if after else state.duration
            end = shown = min(ceiling, max(seconds, start + frame))
        state.cuts[index] = (start, end)
        if state.kept < _M.MIN_RANGE_S:
            state.cuts[index] = before
            return None
        return shown
