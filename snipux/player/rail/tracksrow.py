"""The microphone's row and the computer's: each sound's clip, and which
part of it a press is on."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen

from ...annotate.colours import rgba
from ..tracks import SoundTracks, Track
from . import metrics as m
from .layout import RailLayout

# The order down the timeline, which is the handoff's and not the file's.
ORDER = ("mic", "system")
TINT = {"mic": "#5ad1e6", "system": "#a78bfa"}


class TracksRow:
    def __init__(self, layout: RailLayout):
        self._layout = layout
        self.tracks: SoundTracks | None = None
        self.peaks: dict[str, list[float]] = {}
        self.selected: Track | None = None

    def set_tracks(self, tracks: SoundTracks | None) -> None:
        self.tracks = tracks or None
        self.peaks = {}
        self.selected = None
        self._layout.track_rows = len(tracks.tracks) if tracks else 0

    def ordered(self) -> list[Track]:
        if self.tracks is None:
            return []
        return sorted(self.tracks, key=lambda track: ORDER.index(track.kind))

    def row(self, track: Track) -> QRectF:
        return self._layout.audio_row(self.ordered().index(track))

    def clip(self, track: Track) -> QRectF:
        row = self.row(track)
        left, right = self._layout.x_for(track.start), self._layout.x_for(track.end)
        return QRectF(left, row.top(), max(8.0, right - left), row.height())

    def at(self, pos: QPointF) -> tuple[Track, str] | None:
        """The sound a press at `pos` is on, and which part of it: "in", "out"
        or "move" for one split off, "select" for one linked."""
        for track in self.ordered():
            if not self.row(track).adjusted(0, -2, 0, 2).contains(pos):
                continue
            if track.linked:
                return track, "select"
            rect = self.clip(track)
            grab = min(m.SEGMENT_GRAB, rect.width() / 3)
            if pos.x() <= rect.left() + grab:
                return track, "in"
            if pos.x() >= rect.right() - grab:
                return track, "out"
            return track, "move"
        return None

    # -- paint -----------------------------------------------------------

    def paint(self, painter: QPainter) -> None:
        for track in self.ordered():
            self._paint_track(painter, track)

    def _paint_track(self, painter: QPainter, track: Track) -> None:
        colour = QColor(TINT[track.kind] if track.heard else m.AUDIO_MUTED)
        row = self.row(track)
        rect = self.clip(track)
        selected = track is self.selected
        ghost = QColor(colour)
        ghost.setAlphaF(0.10 if not track.deleted else 0.04)
        painter.setPen(QPen(rgba(colour.name(), 0.55 if selected else 0.30), 1.5 if selected else 1))
        painter.setBrush(ghost)
        if not track.linked:
            # Where the sound could be, behind what is heard.
            painter.setPen(QPen(rgba(colour.name(), 0.18), 1, Qt.PenStyle.DashLine))
            painter.drawRoundedRect(row.adjusted(0.5, 0.5, -0.5, -0.5), 5, 5)
            painter.setPen(QPen(QColor(m.PLAYHEAD) if selected else rgba(colour.name(), 0.7), 1.5 if selected else 1))
        painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 5, 5)
        if not track.deleted:
            self._paint_peaks(painter, track, rect, colour)

    def _paint_peaks(self, painter: QPainter, track: Track, rect: QRectF, colour: QColor) -> None:
        peaks = self.peaks.get(track.kind, [])
        if not peaks:
            return
        painter.save()
        painter.setClipRect(rect, Qt.ClipOperation.IntersectClip)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colour)
        # The whole of its audio, placed where it is now.
        left = self._layout.x_for(track.shift)
        width = self._layout.x_for(self._layout.state.duration) / len(peaks)
        for index, peak in enumerate(peaks):
            height = max(2.0, peak * (rect.height() - 10))
            painter.drawRoundedRect(
                QRectF(left + index * width + 0.5, rect.center().y() - height / 2,
                       max(1.0, width - 2), height), 1, 1,
            )
        painter.restore()
