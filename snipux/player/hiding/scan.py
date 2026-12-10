"""One check of a recording for sensitive text, from its first kept frame to
its last.

Frames come from `FrameSource`, the same Qt decode an export without
ffmpeg runs on, so nothing here needs one. Each frame a quarter second
apart goes to a `Worker`, which reads it or not (`Sampler`) one after
another; the decoder is paused while three wait, because reading is far
slower than decoding and a queue of 4K frames is 33 MB each.
"""

from __future__ import annotations

import threading
from functools import partial
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QRectF, Signal
from PySide6.QtGui import QImage

from ... import log, sensitive
from ...worker import Worker
from ..export.frames import FrameSource
from ..export.kept import KeptRange
from ..trim import TrimState
from .sampling import LOOK_EVERY_S, Sample, Sampler
from .spans import covered
from ...i18n import tr


class SensitiveScan(QObject):
    """Reports `progressed` as it goes, and then once either `finished`, with
    a `spans.Covered` per value found, or `failed`, with why. Neither after
    `cancel`."""

    progressed = Signal(float)
    finished = Signal(list)
    failed = Signal(str)

    _HOLD_AT = 3
    _GO_ON_AT = 1

    def __init__(
        self,
        path: Path,
        state: TrimState,
        read: Callable[[QImage], list[QRectF]],
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._kept = KeptRange.of(state)
        self._sampler = Sampler(read)
        # Set from this thread, read from the worker's: frames already
        # queued are dropped unread once it is.
        self._stopping = threading.Event()
        self._over = False
        self._samples: list[Sample] = []
        self._outstanding = 0
        self._next_look = float("-inf")
        self._worker: Worker | None = None
        self._source = self._make_source(path)

    def _make_source(self, path: Path) -> FrameSource:
        source = FrameSource(
            path, self._kept,
            behind=lambda: self._outstanding, wants=self._wants,
            hold_at=self._HOLD_AT, go_on_at=self._GO_ON_AT, slows_down=False,
            parent=self,
        )
        source.loaded.connect(source.play)
        source.arrived.connect(self._pump)
        source.failed.connect(self._fail)
        return source

    def start(self) -> None:
        self._worker = Worker("snipux-hide-sensitive-video")
        self._source.open()

    def cancel(self) -> None:
        """Stop, and say nothing more."""
        self._end()

    # -- frames in -----------------------------------------------------------

    def _wants(self, position: float) -> bool:
        if position < self._next_look:
            return False
        self._next_look = position + LOOK_EVERY_S
        return True

    def _pump(self) -> None:
        source = self._source
        while source.pending and not self._over:
            position, image = source.pending.pop(0)
            self._outstanding += 1
            self._worker.run(partial(self._take, position, image), self._taken)
        if not self._over:
            source.keep_pace()
            self._finish_if_done()

    def _take(self, position: float, image: QImage) -> Sample | None:
        """On the worker's thread."""
        if self._stopping.is_set():
            return None
        return self._sampler.take(position, image)

    # -- samples out ---------------------------------------------------------

    def _taken(self, sample: Sample | None, error: Exception | None) -> None:
        if self._over:
            return
        self._outstanding -= 1
        if error is not None:
            self._fail(_reason(error))
            return
        self._samples.append(sample)
        done = self._kept.offset(sample.at) / self._kept.length
        self.progressed.emit(min(1.0, done))
        self._source.keep_pace()
        self._finish_if_done()

    def _finish_if_done(self) -> None:
        source = self._source
        if self._over or not source.ended or source.pending or self._outstanding:
            return
        samples = self._samples
        self._end()
        if not samples:
            self.failed.emit(tr("no frames of it could be read"))
            return
        self.finished.emit(covered(samples))

    def _fail(self, why: str) -> None:
        if self._over:
            return
        self._end()
        self.failed.emit(why)

    def _end(self) -> None:
        if self._over:
            return
        self._over = True
        self._stopping.set()
        if self._source.player is not None:
            self._source.stop()
        if self._worker is not None:
            self._worker.stop()


def _reason(error: Exception) -> str:
    if isinstance(error, sensitive.RecognitionFailed):
        return str(error)
    log.note(f"Note: text recognition stopped unexpectedly: {error!r}")
    return tr("text recognition stopped unexpectedly")
