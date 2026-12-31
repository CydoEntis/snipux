"""An export made frame by frame, out of what Qt decodes."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QRect, QRectF
from PySide6.QtGui import QImage, QPainter

from ...shapes import Shape, render
from ..closeups.path import ViewPath
from ..trim import TrimState
from .base import Export
from .frames import FrameSource
from .kept import KeptRange


class DecodedExport(Export):
    """Source -> `FrameSource` -> the marks and the crop -> whatever a
    subclass writes it to.

    A subclass says how one frame is written (`_write`), how many are still
    to be (`_behind`), and how the file is closed (`_finish_writing`).
    """

    # Whole frames, 33 MB of one at 4K: see `FrameSource`.
    _HOLD_AT = 8
    _GO_ON_AT = 3

    def __init__(
        self,
        source: Path,
        destination: Path,
        state: TrimState,
        *,
        marks: list[Shape] = (),
        crop: QRect | None = None,
        views: ViewPath | None = None,
        parent: QObject | None = None,
    ):
        super().__init__(destination, parent)
        # In the video's own pixels, drawn onto every frame; and the part of
        # it that is kept, likewise.
        self._marks = list(marks)
        self._crop = crop
        # Which part of that is on screen when.
        self._views = views
        self._kept = KeptRange.of(state)
        self._stop_requested = False
        # How many frames were handed over, how far into what is kept the
        # last of them is, and how far it has been said to be.
        self._handed_over = 0
        self._reached = 0.0
        self._told = 0.0
        self._source = FrameSource(
            source, self._kept,
            behind=self._behind, wants=self._wants,
            hold_at=self._HOLD_AT, go_on_at=self._GO_ON_AT, parent=self,
        )
        self._source.arrived.connect(self._pump)
        self._source.loaded.connect(self._on_loaded)
        self._source.failed.connect(self._fail)

    # -- for a subclass to say -----------------------------------------------

    def _behind(self) -> int:
        """How many frames are handed over and not yet in the file."""
        raise NotImplementedError

    def _wants(self, position: float) -> bool:
        """Whether the frame at `position` (seconds into the source) is one
        to write."""
        return True

    def _write(self, position: float, image: QImage) -> bool:
        """Whether it was one to write after all."""
        raise NotImplementedError

    def _finish_writing(self) -> None:
        raise NotImplementedError

    # -- the frames ----------------------------------------------------------

    def start(self) -> None:
        self._source.open()

    def _on_loaded(self) -> None:
        self._source.play()

    def _pump(self) -> None:
        source = self._source
        while source.pending and not self._done:
            position, image = source.pending.pop(0)
            if self._write(position, image):
                self._handed_over += 1
                self._reached = min(1.0, self._kept.offset(position) / self._kept.length)
                self._tell()
        if source.ended and not source.pending:
            self._stop()

    def _tell(self) -> None:
        """How much is in the file. Said of what is only handed over, it
        stood at 78% for as long as two hundred frames took to go in."""
        if self._done or not self._handed_over:
            return
        there = self._reached * (1 - self._behind() / self._handed_over)
        if there > self._told:
            self._told = there
            self.progressed.emit(there)

    def _inked(self, image: QImage, position: float) -> QImage:
        """The frame from `position` with the marks on it that are on then,
        and the crop taken out of it."""
        marks = [mark for mark in self._marks if mark.shows_at(position)]
        if marks:
            image = render(image, marks)
        if self._crop is not None:
            image = image.copy(self._crop)
        if self._views is None:
            return image
        return _close_up(image, self._views.at(self._kept.offset(position)))

    def _stop(self) -> None:
        """Every frame there will be has been decoded."""
        if self._done or self._stop_requested:
            return
        self._stop_requested = True
        self._source.halt()
        self._finish_writing()


def _close_up(image: QImage, view: QRectF) -> QImage:
    """`view` of `image`, as big as it is. Not a copy of whole pixels made
    bigger: a picture on the move would shake."""
    whole = QRectF(image.rect())
    if view == whole:
        return image
    closer = QImage(image.size(), image.format())
    painter = QPainter(closer)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.drawImage(whole, image, view)
    painter.end()
    return closer
