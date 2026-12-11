"""The names down the left of the timeline, and each row's own buttons."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from ...i18n import tr
from ...winchrome import ui_font
from ..rail import metrics as m
from ..transport.button import BarButton

WIDTH = 140
_BUTTON = 22


class TrackHeaders(QWidget):
    """Rows line up with the timeline's, from the same numbers."""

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

    def set_has_audio(self, has_audio: bool) -> None:
        self._has_audio = has_audio
        self.mute_button.setVisible(has_audio)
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
        if self._has_audio:
            rows.append((tr("Audio"), (m.AUDIO_TOP, m.AUDIO_H)))
        for name, (top, height) in rows:
            painter.drawText(
                QRectF(0, top, WIDTH - _BUTTON - 18, height),
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), name,
            )
        painter.end()
