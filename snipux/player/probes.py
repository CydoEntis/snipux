"""What is read once from a file for the rail to show."""

from __future__ import annotations

from PySide6.QtCore import QObject

from ..design import tokens
from .edit import Edit
from .filmstrip import FilmstripProbe
from .rail import TimelineRail
from .rail.metrics import FILM_CELLS
from .waveform import WaveformProbe

_M = tokens.PlayerMetric


class Probes(QObject):
    def __init__(self, rail: TimelineRail, parent: QObject | None = None):
        super().__init__(parent)
        self._rail = rail
        self.started = False
        self.filmstrip: FilmstripProbe | None = None
        self.waveform: WaveformProbe | None = None

    def start(self, edit: Edit, *, has_sound: bool) -> None:
        if self.started:
            return
        self.started = True
        length = edit.trim.duration
        self.filmstrip = FilmstripProbe(edit.path, length, FILM_CELLS, self)
        self.filmstrip.cell_ready.connect(self._rail.set_thumbnail)
        if has_sound:
            self._rail.expect_audio()
            self.waveform = WaveformProbe(edit.path, length, _M.WAVE_BARS, self)
            self.waveform.ready.connect(self._on_peaks)

    def _on_peaks(self, peaks: list) -> None:
        self._rail.set_peaks(peaks)
        self._rail.sync()

    def drop(self) -> None:
        """Stop the last file's filmstrip and waveform decodes, so nothing
        they deliver late lands on the next file's rail."""
        for probe in (self.filmstrip, self.waveform):
            if probe is not None:
                probe.blockSignals(True)
                probe.deleteLater()
        self.filmstrip = None
        self.waveform = None
        self.started = False
