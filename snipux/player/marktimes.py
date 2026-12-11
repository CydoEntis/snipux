"""When each mark shows."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QObject

from .canvas import VideoCanvas
from .edit import Edit
from .timeline import TimelinePanel
from .times import FOREVER_S


class MarkTimes(QObject):
    """Between frames, as every time a mark is given here is: a frame's own
    is rounded on its way to more than one thing that compares it with
    this."""

    def __init__(
        self,
        edit: Edit,
        canvas: VideoCanvas,
        panel: TimelinePanel,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._trim = edit.trim
        self._canvas = canvas
        panel.show_from_button.clicked.connect(self.show_from)
        panel.show_to_button.clicked.connect(self.show_to)
        panel.show_always_button.clicked.connect(self.show_always)

    def show_from(self) -> None:
        """The selected mark is first on the frame on screen."""
        if self._canvas.selected is not None:
            duration = self._trim.duration
            _start, end = self._canvas.selected.span or (0.0, duration)
            start = self._canvas.shown_at - 0.4 / self._trim.fps
            self.set_span(start, end if end > start else duration)

    def show_to(self) -> None:
        """And here it is the last it is on."""
        if self._canvas.selected is not None:
            start, _end = self._canvas.selected.span or (0.0, self._trim.duration)
            end = self._canvas.shown_at + 0.6 / self._trim.fps
            self.set_span(start if start < end else 0.0, end)

    def show_always(self) -> None:
        if self._canvas.selected is not None:
            self.set_span(0.0, self._trim.duration)

    def set_span(self, start: float, end: float, merging: str = "") -> None:
        """When the selected mark shows, in source time."""
        duration, slack = self._trim.duration, 0.5 / self._trim.fps
        span = (max(0.0, start), min(duration, end))
        # The length a container gives is not always that of its last frame.
        if span[1] >= duration - slack:
            span = (span[0], FOREVER_S)
        if span[0] <= slack and span[1] == FOREVER_S:
            span = None
        mark = self._canvas.selected
        if span != mark.span:
            self._canvas.selection.replace(replace(mark, span=span), merging=merging)
