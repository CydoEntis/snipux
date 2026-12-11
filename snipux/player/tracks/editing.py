"""What is done to the sounds from the timeline and its bar."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from ..edit import Edit
from ..rail import TimelineRail
from .model import SoundTracks, Track


class TrackEditing(QObject):
    """The selected sound, and moving, trimming, muting and removing it."""

    # Selected, or let go of; and the edit has changed.
    selectionChanged = Signal()
    changed = Signal()
    # The one sound is to be written alone.
    exportRequested = Signal(object)

    def __init__(self, edit: Edit, rail: TimelineRail, parent: QObject | None = None):
        super().__init__(parent)
        self._edit = edit
        self._rail = rail
        self.selected: Track | None = None
        self._grip = ""
        self._last = 0.0
        rail.track_pressed.connect(self.begin_drag)
        rail.track_dragged.connect(self.drag)
        rail.track_released.connect(self.end_drag)

    @property
    def tracks(self) -> SoundTracks:
        return self._edit.tracks

    def select(self, track: Track | None) -> None:
        if track is self.selected:
            return
        self.selected = track
        self._rail.select_track(track)
        self.selectionChanged.emit()

    # -- on the timeline -------------------------------------------------

    def begin_drag(self, track: Track, grip: str, seconds: float) -> None:
        self.select(track)
        self._grip = "" if grip == "select" else grip
        self._last = seconds

    def drag(self, seconds: float) -> None:
        track = self.selected
        if track is None or not self._grip:
            return
        tracks = self.tracks
        if self._grip == "move":
            tracks.slide(track, track.shift + seconds - self._last)
        elif self._grip == "in":
            tracks.trim(track, start=seconds)
        else:
            tracks.trim(track, end=seconds)
        self._last = seconds
        self._changed()

    def end_drag(self) -> None:
        self._grip = ""

    # -- the bar and the headers -------------------------------------------

    def toggle_link(self, track: Track) -> None:
        if track.linked:
            self.tracks.split(track)
        else:
            self.tracks.link(track)
        self._changed()

    def toggle_mute(self, track: Track) -> None:
        track.muted = not track.muted
        self._changed()

    def toggle_deleted(self, track: Track) -> None:
        track.deleted = not track.deleted
        self._changed()

    def set_volume(self, track: Track, volume: int) -> None:
        track.volume = volume
        self._changed()

    def _changed(self) -> None:
        self._edit.touch()
        self.changed.emit()
