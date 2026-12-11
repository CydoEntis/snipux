"""Where on the timeline everything is, in its own logical pixels."""

from __future__ import annotations

from PySide6.QtCore import QRectF
from PySide6.QtWidgets import QWidget

from ..trim import TrimState
from . import metrics as m


class RailLayout:
    """A pixel across is a time, and the same time from top to bottom."""

    def __init__(self, rail: QWidget, state: TrimState):
        self._rail = rail
        self.state = state
        # The waveform's row, where the recording has sound.
        self.has_audio = False
        # How many of the recording's sounds have a row to themselves.
        self.track_rows = 0

    @property
    def width(self) -> int:
        return self._rail.width()

    @property
    def audio_rows(self) -> int:
        return self.track_rows or (1 if self.has_audio else 0)

    @property
    def height(self) -> int:
        if not self.audio_rows:
            return m.EFFECTS[0] + m.EFFECTS[1] + 4
        return m.AUDIO_TOP + m.AUDIO_STEP * self.audio_rows - (m.AUDIO_STEP - m.AUDIO_H) + 4

    def row(self, top_and_height: tuple[int, int]) -> QRectF:
        top, height = top_and_height
        return QRectF(0, top, self.width, height)

    def audio_row(self, index: int = 0) -> QRectF:
        return self.row((m.AUDIO_TOP + index * m.AUDIO_STEP, m.AUDIO_H))

    def span_rect(self, start: float, end: float, top_and_height: tuple[int, int]) -> QRectF:
        top, height = top_and_height
        left = self.x_for(start)
        return QRectF(left, top, self.x_for(end) - left, height)

    def cell_rect(self, index: int) -> QRectF:
        width = self.width / m.FILM_CELLS
        return QRectF(index * width, m.VIDEO[0], width, m.VIDEO[1])

    def x_for(self, seconds: float) -> float:
        if self.state.duration <= 0:
            return 0.0
        return seconds / self.state.duration * self.width

    def time_at(self, x: float) -> float:
        if self.width <= 0:
            return 0.0
        fraction = max(0.0, min(1.0, x / self.width))
        return fraction * self.state.duration
