"""What has been decoded for the rail to show."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap

from .layout import RailLayout


class Film:
    """The thumbnails there are so far, by cell, and the waveform's peaks."""

    def __init__(self, layout: RailLayout):
        self._layout = layout
        self.clear()

    def clear(self) -> None:
        """Forget the last file's thumbnails and waveform."""
        self.thumbnails: dict[int, QPixmap] = {}
        self.set_peaks([])
        self.muted = False

    def set_thumbnail(self, index: int, image: QImage) -> None:
        cell = self._layout.cell_rect(index)
        # Laid out at zero width (the window has not been shown yet): keep
        # the image at a size the first real paint can scale from rather
        # than dropping it.
        if cell.width() >= 1 and cell.height() >= 1:
            image = image.scaled(
                cell.size().toSize(),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
        self.thumbnails[index] = QPixmap.fromImage(image)

    def set_peaks(self, peaks: list[float]) -> None:
        self.peaks = peaks
        self._layout.has_audio = bool(peaks)
