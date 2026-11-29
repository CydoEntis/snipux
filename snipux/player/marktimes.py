"""When each mark shows: the row of buttons for it, and the lane."""

from __future__ import annotations

from dataclasses import replace

from PyQt6.QtCore import QObject

from ..shapes import Shape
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
        self._edit = edit
        self._trim = edit.trim
        self._canvas = canvas
        self._panel = panel
        panel.show_from_button.clicked.connect(self.show_from)
        panel.show_to_button.clicked.connect(self.show_to)
        panel.show_always_button.clicked.connect(self.show_always)
        panel.rail.span_changed.connect(self._on_dragged)

    def sync(self) -> None:
        """The row over the rail and the lane under it, for the mark that is
        selected, or the trim where none is."""
        mark = self._canvas.selected
        self._panel.show_row(
            marking=mark is not None, cropping=self._canvas.crop.is_active()
        )
        if mark is not None:
            self._panel.show_always_button.set_muted_look(mark.span is None)
        self._panel.rail.set_spans(
            [self._on(other) for other in self._edit.store.marks if other is not mark],
            None if mark is None else self._on(mark),
        )

    def _on(self, mark: Shape) -> tuple[float, float]:
        start, end = mark.span or (0.0, self._trim.duration)
        return start, min(end, self._trim.duration)

    # -- changing it -------------------------------------------------------

    def show_from(self) -> None:
        """The selected mark is first on the frame on screen."""
        if self._canvas.selected is not None:
            duration = self._trim.duration
            _start, end = self._canvas.selected.span or (0.0, duration)
            start = self._canvas.shown_at - 0.4 / self._trim.fps
            self._set(start, end if end > start else duration)

    def show_to(self) -> None:
        """And here it is the last it is on."""
        if self._canvas.selected is not None:
            start, _end = self._canvas.selected.span or (0.0, self._trim.duration)
            end = self._canvas.shown_at + 0.6 / self._trim.fps
            self._set(start if start < end else 0.0, end)

    def show_always(self) -> None:
        if self._canvas.selected is not None:
            self._set(0.0, self._trim.duration)

    def _on_dragged(self, start: float, end: float) -> None:
        self._set(start, end, merging="span")

    def _set(self, start: float, end: float, merging: str = "") -> None:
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
