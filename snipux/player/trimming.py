"""The trim row's commands: where it starts, where it ends, what is cut and
what is played faster."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from ..design import tokens
from . import speed
from .canvas import VideoCanvas
from .timeline import TimelinePanel
from .times import frame_at
from .trim import TrimState
from .trimsteps import TrimHistory
from ..i18n import tr

_MIN_RANGE_S = tokens.PlayerMetric.MIN_RANGE_S


class Trimming(QObject):
    changed = Signal()
    # Why nothing was cut.
    refused = Signal(str)
    # What was done, in words.
    said = Signal(str)

    def __init__(
        self,
        trim: TrimState,
        canvas: VideoCanvas,
        panel: TimelinePanel,
        history: TrimHistory,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._trim = trim
        self._history = history
        self._canvas = canvas
        self._panel = panel
        # A cut that has been started: the frame it is from.
        self._cut_from: int | None = None
        # And a stretch to play faster.
        self._faster_from: int | None = None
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
        with self._history.step():
            self._trim.start = 0.0
            self._trim.end = self._trim.duration
            self._trim.cuts = []
            self._trim.stretches = []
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
        with self._history.step():
            done = self._trim.cut_out(first / fps, (last + 1) / fps)
        if not done:
            self.refused.emit(tr("That would leave nothing of the recording"))
            return
        self.cancel_cut()
        self.changed.emit()

    def mark_faster(self) -> None:
        """As a cut is made: the frame on screen is the first played faster,
        and the next time, the last. 2x to begin with; its label on the rail
        changes that."""
        fps = self._trim.fps
        at = frame_at(self._canvas.shown_at, fps)
        if self._faster_from is None:
            self._faster_from = at
            self._panel.rail.set_pending_stretch(at / fps)
            self._panel.show_faster_started(True)
            return
        first, last = sorted((self._faster_from, at))
        self.cancel_cut()
        times = speed.TIMES[0]
        self.set_faster(first / fps, (last + 1) / fps, times)
        self.said.emit(
            tr("Plays {times}× faster. Its {times}× on the timeline changes that", times=times)
        )

    def set_faster(self, start: float, end: float, times: int) -> None:
        """`start` to `end` (source time) plays `times` faster; 1 is its own
        speed."""
        with self._history.step():
            self._trim.stretches = speed.with_stretch(
                self._trim.stretches, start, end, times
            )
        self.changed.emit()

    def change_faster(self, index: int, times: int) -> None:
        stretch = self._trim.stretches[index]
        self.set_faster(stretch.start, stretch.end, times)

    def is_speeding(self) -> bool:
        """A stretch to play faster has been started."""
        return self._faster_from is not None

    def is_cutting(self) -> bool:
        """A cut or a stretch to play faster has been started."""
        return self._cut_from is not None or self._faster_from is not None

    def _start_cut(self, frame: int) -> None:
        self._cut_from = frame
        self._panel.rail.set_pending_cut(frame / self._trim.fps)
        self._panel.show_cut_started(True)

    def cancel_cut(self) -> None:
        """Forget a cut or a stretch that was started and not finished."""
        self._cut_from = self._faster_from = None
        self._panel.rail.set_pending_cut(None)
        self._panel.rail.set_pending_stretch(None)
        self._panel.show_cut_started(False)
        self._panel.show_faster_started(False)
