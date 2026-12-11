"""The names down the left of the timeline, and each row's own buttons."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from ...i18n import tr
from ...winchrome import ui_font
from ..rail import metrics as m
from ..tracks import Track
from ..transport.button import BarButton

WIDTH = 140
_BUTTON = 22


class TrackHeaders(QWidget):
    """Rows line up with the timeline's, from the same numbers."""

    # A sound's own link or split button, or mute, by its kind.
    linkClicked = Signal(str)
    muteClicked = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedWidth(WIDTH)
        self._has_audio = False
        self.add_button = BarButton("plus", parent=self)
        self.add_button.setToolTip(tr("Add an effect"))
        self.mute_button = BarButton("speaker", tone="bare", parent=self)
        for button, row in ((self.add_button, m.EFFECTS), (self.mute_button, (m.AUDIO_TOP, m.AUDIO_H))):
            button.setFixedSize(_BUTTON, _BUTTON)
            top = row[0] + (row[1] - _BUTTON) // 2
            button.move(WIDTH - _BUTTON - 12, top)
        self.mute_button.hide()
        self._tracks: list[Track] = []
        self._track_buttons: list[tuple[BarButton, BarButton]] = []

    def set_has_audio(self, has_audio: bool) -> None:
        self._has_audio = has_audio
        self.mute_button.setVisible(has_audio and not self._tracks)
        self.update()

    def set_tracks(self, tracks: list[Track]) -> None:
        """A row, a link button and a mute for each of the recording's
        sounds, in place of the one row for all of it."""
        if [t.kind for t in tracks] == [t.kind for t in self._tracks]:
            self._tracks = tracks
            self.show_tracks()
            return
        for pair in self._track_buttons:
            for button in pair:
                button.deleteLater()
        self._tracks = tracks
        self._track_buttons = [self._make_buttons(index, track) for index, track in enumerate(tracks)]
        self.mute_button.setVisible(self._has_audio and not tracks)
        self.show_tracks()

    def _make_buttons(self, index: int, track: Track) -> tuple[BarButton, BarButton]:
        link = BarButton("join", tone="accent", parent=self)
        mute = BarButton("speaker", tone="bare", parent=self)
        top = m.AUDIO_TOP + index * m.AUDIO_STEP + (m.AUDIO_H - _BUTTON) // 2
        for button, left in ((link, WIDTH - 2 * _BUTTON - 16), (mute, WIDTH - _BUTTON - 12)):
            button.setFixedSize(_BUTTON, _BUTTON)
            button.move(left, top)
            button.show()
        link.clicked.connect(lambda kind=track.kind: self.linkClicked.emit(kind))
        mute.clicked.connect(lambda kind=track.kind: self.muteClicked.emit(kind))
        return link, mute

    def show_tracks(self) -> None:
        """Each button as its sound is now."""
        for track, (link, mute) in zip(self._tracks, self._track_buttons):
            link.set_tone("accent" if track.linked else "idle")
            link.setToolTip(
                tr("Linked to the video: click to split it off") if track.linked
                else tr("Split from the video: click to link it again")
            )
            mute.set_glyph("mute" if track.muted else "speaker")
            mute.set_tone("danger" if track.muted else "bare")
            mute.setToolTip(tr("Unmute") if track.muted else tr("Mute"))
        self.update()

    def show_muted(self, muted: bool) -> None:
        self.mute_button.set_glyph("mute" if muted else "speaker")
        self.mute_button.set_tone("danger" if muted else "bare")
        self.mute_button.setToolTip(
            tr("Unmute — the export keeps audio (M)")
            if muted
            else tr("Mute — the export drops the audio track (M)")
        )

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setFont(ui_font(12, 400))
        painter.setPen(QColor("#c9cbd0"))
        rows = [(tr("Video"), m.VIDEO), (tr("Effects"), m.EFFECTS)]
        if self._tracks:
            names = {"mic": tr("Mic"), "system": tr("System audio")}
            rows += [
                (names[track.kind], (m.AUDIO_TOP + index * m.AUDIO_STEP, m.AUDIO_H))
                for index, track in enumerate(self._tracks)
            ]
        elif self._has_audio:
            rows.append((tr("Audio"), (m.AUDIO_TOP, m.AUDIO_H)))
        for name, (top, height) in rows:
            painter.drawText(
                QRectF(0, top, WIDTH - _BUTTON - 18, height),
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), name,
            )
        painter.end()
