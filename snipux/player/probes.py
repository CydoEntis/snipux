"""What is read once from a file for the rail to show."""

from __future__ import annotations

from PySide6.QtCore import QObject

from ..design import tokens
from .edit import Edit
from .export import system_ffmpeg
from .filmstrip import FilmstripProbe
from .rail import TimelineRail
from .rail.metrics import FILM_CELLS
from .tracks import SoundTracks, audio_track_count
from .tracks.waveforms import TrackWaveforms
from .waveform import WaveformProbe

_M = tokens.PlayerMetric


class Probes(QObject):
    def __init__(self, rail: TimelineRail, parent: QObject | None = None):
        super().__init__(parent)
        self._rail = rail
        self.started = False
        self.filmstrip: FilmstripProbe | None = None
        self.waveform: WaveformProbe | None = None
        self.sounds: TrackWaveforms | None = None

    def start(self, edit: Edit, *, has_sound: bool) -> None:
        if self.started:
            return
        self.started = True
        length = edit.trim.duration
        self.filmstrip = FilmstripProbe(edit.path, length, FILM_CELLS, self)
        self.filmstrip.cell_ready.connect(self._rail.set_thumbnail)
        if not has_sound:
            return
        self._rail.expect_audio()
        if not self._start_sounds(edit, length):
            self.waveform = WaveformProbe(edit.path, length, _M.WAVE_BARS, self)
            self.waveform.ready.connect(self._on_peaks)

    def _start_sounds(self, edit: Edit, length: float) -> bool:
        """A row and a waveform for each of the sounds, where the recording
        has them apart and there is an ffmpeg to tell them apart with."""
        binary = system_ffmpeg()
        count = audio_track_count(edit.path) if binary else 0
        tracks = SoundTracks(count, length)
        if not tracks:
            return False
        edit.tracks = tracks
        self._rail.set_tracks(tracks)
        self.sounds = TrackWaveforms(binary, edit.path, list(tracks), _M.WAVE_BARS, self)
        self.sounds.ready.connect(self._rail.set_track_peaks)
        return True

    def _on_peaks(self, peaks: list) -> None:
        self._rail.set_peaks(peaks)
        self._rail.sync()

    def drop(self) -> None:
        """Stop the last file's filmstrip and waveform decodes, so nothing
        they deliver late lands on the next file's rail."""
        if self.sounds is not None:
            self.sounds.drop()
        for probe in (self.filmstrip, self.waveform, self.sounds):
            if probe is not None:
                probe.blockSignals(True)
                probe.deleteLater()
        self.filmstrip = None
        self.waveform = None
        self.sounds = None
        self.started = False
