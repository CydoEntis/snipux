"""The filmstrip's thumbnails, decoded once when a file opens."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QImage
from PySide6.QtMultimedia import QMediaPlayer, QVideoSink

from ..design import tokens
from ..history import is_blank
from .rail.film import Film

# What a filmstrip cell can show at most: the rail's whole height, and a
# sixteenth of a window as wide as a 4K screen.
THUMBNAIL_BOX = QSize(240, tokens.PlayerMetric.RAIL_H)


def thumbnail(image: QImage) -> QImage:
    """`image` shrunk to cover `THUMBNAIL_BOX`, in memory of its own.

    A decoded frame is the size of the recording -- 14MB for a 2560x1440
    monitor -- and the rail draws it 44 pixels tall. Sixteen were copied
    at full size and, when they arrived before the window had been laid
    out, held at full size. Shrinking is cheaper than the copy it replaces
    (measured: 0.23ms against 1.47ms for that frame), and the rail's own
    scaling to the cell then starts from about 130KB. It does not make the
    strip arrive sooner: sixteen seeks and decodes of that recording take
    about 0.9s either way, spread over as many turns of the event loop.

    Covering the box rather than fitting inside it, because the rail fills
    a cell by expanding: a thumbnail any smaller on either side would be
    stretched back up. A frame that does not cover it already is copied as
    it is.
    """
    box = THUMBNAIL_BOX
    if image.width() <= box.width() or image.height() <= box.height():
        return image.copy()
    return image.scaled(
        box,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )


def picture_of(frame: QImage | None, film: Film) -> QImage | None:
    """What a recording is recognised by."""
    if frame is None or not is_blank(frame):
        return frame
    for _index, cell in sorted(film.thumbnails.items()):
        seen = cell.toImage()
        if not is_blank(seen):
            return seen
    return frame


class FilmstripProbe(QObject):
    """Decodes `cells` evenly-spaced thumbnails from a video, one at a time.

    Its own `QMediaPlayer`, paused, with no audio output: seeking a paused
    player makes the ffmpeg backend deliver exactly one frame for the seek
    target, which is the cheapest frame grab Qt offers and lands within a
    frame of where it was asked (measured: 200ms asked, 166ms delivered).

    One at a time, chained through the frame signal rather than fired as a
    batch, because a burst of seeks coalesces -- the backend is free to drop
    an outstanding seek when a newer one arrives, and the strip comes back
    with holes.

    Failure is silent by design: a cell that never arrives stays a flat tone
    in the rail. A thumbnail is decoration on a control that works without
    it, and a codec this build cannot decode must not stop the window from
    opening.
    """

    cell_ready = Signal(int, QImage)
    finished = Signal()

    def __init__(self, path: Path, duration_s: float, cells: int, parent=None):
        super().__init__(parent)
        self._duration_s = duration_s
        self._cells = cells
        self._wanted: int | None = None
        self._done = False

        self._sink = QVideoSink(self)
        self._player = QMediaPlayer(self)
        self._player.setVideoSink(self._sink)
        self._sink.videoFrameChanged.connect(self._on_frame)
        self._player.mediaStatusChanged.connect(self._on_status)
        self._player.errorOccurred.connect(self._on_error)
        self._player.setSource(QUrl.fromLocalFile(str(path)))

    def _target_ms(self, index: int) -> int:
        # Mid-cell rather than cell-start: a cell shows what is in the
        # middle of the slice it represents, and the frame at t=0 of a
        # screen recording is often the desktop before anything happened.
        fraction = (index + 0.5) / self._cells
        return int(fraction * self._duration_s * 1000)

    def _on_status(self, status) -> None:
        if self._done or self._wanted is not None:
            return
        if status == QMediaPlayer.MediaStatus.LoadedMedia:
            self._player.pause()
            self._request(0)

    def _request(self, index: int) -> None:
        self._wanted = index
        self._player.setPosition(self._target_ms(index))

    def _on_error(self, *_reason) -> None:
        self._finish()

    def _on_frame(self, frame) -> None:
        index = self._wanted
        if self._done or index is None or not frame.isValid():
            return
        image = frame.toImage()
        self._wanted = None
        if not image.isNull():
            self.cell_ready.emit(index, thumbnail(image))
        if index + 1 < self._cells:
            QTimer.singleShot(0, lambda: self._request(index + 1))
        else:
            self._finish()

    def _finish(self) -> None:
        if self._done:
            return
        self._done = True
        self._player.stop()
        self._player.setSource(QUrl())
        self.finished.emit()
