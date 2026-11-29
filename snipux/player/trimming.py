"""The trim row's commands: where it starts, where it ends, what is cut."""

from __future__ import annotations

from PyQt6.QtCore import QObject, pyqtSignal

from ..design import tokens
from .canvas import VideoCanvas
from .timeline import TimelinePanel
from .times import frame_at
from .trim import TrimState

_MIN_RANGE_S = tokens.PlayerMetric.MIN_RANGE_S


class Trimming(QObject):
    changed = pyqtSignal()
    # Why nothing was cut.
    refused = pyqtSignal(str)

    def __init__(
        self,
        trim: TrimState,
        canvas: VideoCanvas,
        panel: TimelinePanel,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._trim = trim
        self._canvas = canvas
        self._panel = panel
        # A cut that has been started: the frame it is from.
        self._cut_from: int | None = None
        panel.mark_in_button.clicked.connect(self.mark_in)
        panel.mark_out_button.clicked.connect(self.mark_out)
        panel.cut_button.clicked.connect(self.mark_cut)
        panel.reset_button.clicked.connect(self.reset)

    def mark_in(self) -> None:
        # The frame on screen is the first one kept, so from where it starts.
        trim = self._trim
        start = frame_at(trim.position, trim.fps) / trim.fps
        trim.start = max(0.0, min(start, trim.end - _MIN_RANGE_S))
        self.changed.emit()

    def mark_out(self) -> None:
        # And here the last one kept, so to where it ends.
        trim = self._trim
        end = (frame_at(trim.position, trim.fps) + 1) / trim.fps
        trim.end = min(trim.duration, max(end, trim.start + _MIN_RANGE_S))
        self.changed.emit()

    def reset(self) -> None:
        self._trim.start = 0.0
        self._trim.end = self._trim.duration
        self._trim.cuts = []
        self.cancel_cut()
        self.changed.emit()

    def mark_cut(self) -> None:
        """The frame on screen is the first left out; and the next time, the
        last."""
        fps = self._trim.fps
        at = frame_at(self._canvas.shown_at, fps)
        if self._cut_from is None:
            self._start_cut(at)
            return
        first, last = sorted((self._cut_from, at))
        if not self._trim.cut_out(first / fps, (last + 1) / fps):
            self.refused.emit("That would leave nothing of the recording")
            return
        self.cancel_cut()
        self.changed.emit()

    def is_cutting(self) -> bool:
        return self._cut_from is not None

    def _start_cut(self, frame: int) -> None:
        self._cut_from = frame
        self._panel.rail.set_pending_cut(frame / self._trim.fps)
        self._panel.show_cut_started(True)

    def cancel_cut(self) -> None:
        """Forget a cut that was started and not finished."""
        self._cut_from = None
        self._panel.rail.set_pending_cut(None)
        self._panel.show_cut_started(False)
