"""A GIF without ffmpeg."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QRect, Qt
from PySide6.QtGui import QImage

from ....shapes import Shape
from ...closeups.path import ViewPath
from ...trim import TrimState
from ..decoded import DecodedExport
from .thread import GifThread
from ....i18n import tr


class GifExporter(DecodedExport):
    # ffmpeg's own two numbers here -- see `ffmpeg.arguments`.
    _RATE = 15
    _MAX_WIDTH = 640
    # Scaled down before they wait: a megabyte each.
    _HOLD_AT = 60
    _GO_ON_AT = 20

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
        super().__init__(
            source, destination, state, marks=marks, crop=crop, views=views, parent=parent
        )
        self._next_at = 0.0
        # When in the source the last frame written is from.
        self._last_at: float | None = None
        self._file = GifThread(self._part, destination.name, self)
        self._file.wrote_one.connect(self._source.keep_pace)
        self._file.closed.connect(self._on_closed)

    def _behind(self) -> int:
        return self._file.waiting

    def _wants(self, position: float) -> bool:
        if self._kept.offset(position) < self._next_at:
            return False
        # On a grid from the in-point, so that a source whose own rate is no
        # multiple of this one does not drift under it. The slack is a WebM's
        # whole milliseconds, and the same on both lines: taken as early and
        # counted as late, a frame would let the one after it through too.
        slack = 0.002
        taken = int((self._kept.offset(position) + slack) * self._RATE)
        self._next_at = (taken + 1) / self._RATE - slack
        return True

    def _write(self, position: float, image: QImage) -> bool:
        if self._last_at is not None and position <= self._last_at:
            return False
        self._last_at = position
        image = self._inked(image, position)
        if image.width() > self._MAX_WIDTH:
            image = image.scaledToWidth(
                self._MAX_WIDTH, Qt.TransformationMode.SmoothTransformation
            )
        self._file.add(image, self._kept.offset(position))
        return True

    def _finish_writing(self) -> None:
        if not self._file.has_started:
            self._fail(tr("there was nothing in that range to export"))
            return
        # Shown until the out-point, or for one frame where that is only a
        # cap on a clip of unknown length. In output time: the last frame of
        # a stretch played faster is still shown for a whole frame.
        last = self._kept.offset(self._last_at) + 1 / self._RATE
        self._file.end(min(self._kept.length, last))

    def _on_closed(self, why: str) -> None:
        if self._done:
            # Cancelled, and only now is the file closed.
            self._remove_unfinished()
        elif why:
            self._fail(why)
        else:
            self._announce(self._part)

    def _shut_down(self) -> None:
        self._source.stop()
        self._file.stop()
        super()._shut_down()
