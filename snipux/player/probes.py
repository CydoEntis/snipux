"""What is read once from a file for the rail to show."""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, Signal

from ..design import tokens
from .edit import Edit
from .export import system_ffmpeg
from .ffmpegfilm import FfmpegFilm
from .filmstrip import THUMBNAIL_BOX, FilmstripProbe
from .playback import Playback
from .rail import TimelineRail
from .rail.metrics import FILM_CELLS
from .tracks import SoundTracks, audio_track_count, whole_sound
from .tracks.waveforms import TrackWaveforms
from .waveform import WaveformProbe

_M = tokens.PlayerMetric


# A recording that shows no picture by then is one that has none.
_NO_PICTURE_MS = 1500


class Probes(QObject):
    """Not before the recording's first picture is up: these decode the same
    file, and it is the picture somebody is waiting for."""

    # The filmstrip is whole.
    filmed = Signal()

    def __init__(
        self, rail: TimelineRail, edit: Edit, playback: Playback,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._rail = rail
        self._edit = edit
        self._playback = playback
        self._late = QTimer(self, singleShot=True)
        self._late.timeout.connect(self.start)
        playback.opened.connect(self._start_late)
        playback.pictureReady.connect(self._start_soon)
        self.started = False
        self.filmstrip: FfmpegFilm | FilmstripProbe | None = None
        self.waveform: WaveformProbe | None = None
        self.sounds: TrackWaveforms | None = None

    def _start_late(self) -> None:
        self._late.start(_NO_PICTURE_MS)

    def _start_soon(self) -> None:
        # Once it has been painted, too.
        self._late.start(0)

    def start(self) -> None:
        if self.started:
            return
        self.started = True
        edit = self._edit
        length = edit.trim.duration
        self.filmstrip = self._film_of(edit, length)
        self.filmstrip.cell_ready.connect(self._rail.set_thumbnail)
        self.filmstrip.finished.connect(self.filmed)
        if not self._playback.has_sound():
            return
        self._rail.expect_audio()
        if not self._start_sounds(edit, length):
            self._start_waveform(edit, length)

    def _film_of(self, edit: Edit, length: float) -> FfmpegFilm | FilmstripProbe:
        binary = system_ffmpeg()
        if binary is None:
            return FilmstripProbe(edit.path, length, FILM_CELLS, self)
        return FfmpegFilm(binary, edit.path, length, FILM_CELLS, THUMBNAIL_BOX, self)

    def _start_waveform(self, edit: Edit, length: float) -> None:
        binary = system_ffmpeg()
        if binary is None:
            self.waveform = WaveformProbe(edit.path, length, _M.WAVE_BARS, self)
            self.waveform.ready.connect(self._on_peaks)
            return
        self.sounds = TrackWaveforms(binary, edit.path, [whole_sound(length)], _M.WAVE_BARS, self)
        self.sounds.ready.connect(self._on_whole_sound)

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

    def _on_whole_sound(self, _kind: str, peaks: list) -> None:
        self._on_peaks(peaks)

    def _on_peaks(self, peaks: list) -> None:
        self._rail.set_peaks(peaks)
        self._rail.sync()

    def drop(self) -> None:
        """Stop the last file's filmstrip and waveform decodes, so nothing
        they deliver late lands on the next file's rail."""
        self._late.stop()
        for asked in (self.sounds, self.filmstrip):
            if isinstance(asked, (TrackWaveforms, FfmpegFilm)):
                asked.drop()
        for probe in (self.filmstrip, self.waveform, self.sounds):
            if probe is not None:
                probe.blockSignals(True)
                probe.deleteLater()
        self.filmstrip = None
        self.waveform = None
        self.sounds = None
        self.started = False
