"""Where on the rail everything is, in the rail's own logical pixels."""

from __future__ import annotations

from PySide6.QtCore import QRectF
from PySide6.QtWidgets import QWidget

from ...design import tokens
from ..trim import TrimState

_M = tokens.PlayerMetric


class RailLayout:
    """A pixel across is a time, and the same time from top to bottom."""

    def __init__(self, rail: QWidget, state: TrimState):
        self._rail = rail
        self.state = state
        # The lane under the rail, and the waveform on it.
        self.has_lane = False
        self.has_audio = False

    @property
    def width(self) -> int:
        return self._rail.width()

    @property
    def bottom(self) -> int:
        """Where the rail ends and the lane under it starts."""
        return self._rail.height() - (_M.LANE_H if self.has_lane else 0)

    @property
    def film_top(self) -> int:
        return _M.RULER_H

    @property
    def film_height(self) -> int:
        # With no audio track the filmstrip takes the waveform's height
        # rather than leaving a dead band -- there is nothing to say there.
        if self.has_audio:
            return _M.FILMSTRIP_H
        return self.bottom - _M.RULER_H

    @property
    def wave_top(self) -> int:
        return _M.RULER_H + _M.FILMSTRIP_H

    def cell_rect(self, index: int) -> QRectF:
        width = self.width / _M.FILMSTRIP_CELLS
        return QRectF(index * width, self.film_top, width, self.film_height)

    def x_for(self, seconds: float) -> float:
        if self.state.duration <= 0:
            return 0.0
        return seconds / self.state.duration * self.width

    def time_at(self, x: float) -> float:
        if self.width <= 0:
            return 0.0
        fraction = max(0.0, min(1.0, x / self.width))
        return fraction * self.state.duration
