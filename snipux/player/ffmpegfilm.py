"""The filmstrip's thumbnails where there is an ffmpeg to make them: beside
the window, which Qt's own way of it has wait for every one."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QSize, Signal
from PySide6.QtGui import QImage

from .reading import Reading

# Two at a time: the one that is seeking leaves the disk to the other.
_TOGETHER = 2
# With less than this from one to the next, the picture nearest to be had
# without decoding what lies between would be the same one twice.
_NEAR_ENOUGH_S = 3.0


class FfmpegFilm(QObject):
    """What `FilmstripProbe` is, and as quiet when it fails. All of it comes
    at once: for every picture on its own the whole page was drawn again."""

    cell_ready = Signal(int, QImage)
    finished = Signal()

    def __init__(
        self, binary: str, path: Path, duration_s: float, cells: int, box: QSize,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._binary, self._path, self._box = binary, path, box
        self._apart = duration_s / cells
        self._made: dict[int, QImage] = {}
        self._readings: list[Reading] = []
        for first in range(_TOGETHER):
            self._read(range(first, cells, _TOGETHER))
        self._left = len(self._readings)

    def _read(self, cells: range) -> None:
        reading = Reading(
            [[self._binary, *self._arguments(cell)] for cell in cells],
            lambda wrote: dict(zip(cells, map(QImage.fromData, wrote))),
        )
        reading.done.connect(self._on_read)
        self._readings.append(reading)
        reading.start()

    def _arguments(self, cell: int) -> list[str]:
        # The middle of what the cell stands for: see `FilmstripProbe`.
        at = (cell + 0.5) * self._apart
        roughly = ["-noaccurate_seek"] if self._apart >= _NEAR_ENOUGH_S else []
        size = f"{self._box.width()}:{self._box.height()}"
        return [
            # One core each, or the window is kept waiting for one.
            "-v", "error", "-nostdin", "-threads", "1", *roughly, "-ss", f"{at:.3f}", "-i", str(self._path),
            "-frames:v", "1", "-an", "-sn",
            "-vf", f"scale={size}:force_original_aspect_ratio=increase",
            "-f", "image2pipe", "-c:v", "bmp", "-",
        ]

    def _on_read(self, made: dict[int, QImage]) -> None:
        self._made.update(made)
        self._left -= 1
        if self._left:
            return
        for cell, picture in sorted(self._made.items()):
            if not picture.isNull():
                self.cell_ready.emit(cell, picture)
        self.finished.emit()

    def drop(self) -> None:
        for reading in self._readings:
            reading.drop()
