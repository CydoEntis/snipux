"""The bar over the timeline for the sound that is selected on it."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSlider, QWidget

from ...i18n import tr
from ...winchrome import ui_font
from ..rail.tracksrow import TINT
from ..tracks import Track
from ..tracks.model import VOLUME_MAX

_NAMES = {"mic": tr("Microphone"), "system": tr("Computer sound")}
_BUTTON = (
    "QPushButton { color: #e4e5e8; background: rgba(255, 255, 255, 0.07);"
    " border: none; border-radius: 7px; padding: 5px 12px; }"
    "QPushButton:hover { background: rgba(255, 255, 255, 0.13); }"
)
_DANGER = (
    "QPushButton { color: #ff9b91; background: rgba(255, 107, 94, 0.12);"
    " border: none; border-radius: 7px; padding: 5px 12px; }"
    "QPushButton:hover { background: rgba(255, 107, 94, 0.22); }"
)


class TrackBar(QWidget):
    """What it is, how loud, and what can be done with it. Volume, mute and
    the removal are for the export: playback is the file's own mix."""

    volumeChosen = Signal(int)
    muteClicked = Signal()
    deleteClicked = Signal()
    exportClicked = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("trackbar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(
            "QWidget#trackbar { background: rgba(255, 255, 255, 0.04); border-radius: 8px; }"
        )
        self.setFixedHeight(32)
        self.dot = QLabel()
        self.dot.setFixedSize(9, 9)
        self.name_label = _label(600, "#f4f4f5")
        self.volume_label = _label(400, "#c9cbd0", tr("Volume"))
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, VOLUME_MAX)
        self.slider.setFixedWidth(120)
        self.slider.valueChanged.connect(self._on_volume)
        self.readout = _label(400, "#c9cbd0")
        self.readout.setMinimumWidth(36)
        self.hint_label = _label(400, "#6f747c", tr("Applies to the export"))
        self.mute_button = _button("", _BUTTON, self.muteClicked)
        self.delete_button = _button("", _DANGER, self.deleteClicked)
        self.export_button = _button(tr("Export this track"), _BUTTON, self.exportClicked)
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 2, 4, 2)
        row.setSpacing(8)
        for widget in (self.dot, self.name_label, self.volume_label, self.slider, self.readout):
            row.addWidget(widget)
        row.addWidget(self.hint_label)
        row.addStretch(1)
        for button in (self.mute_button, self.export_button, self.delete_button):
            row.addWidget(button)
        self.hide()

    def show_track(self, track: Track | None) -> None:
        self.setVisible(track is not None)
        if track is None:
            return
        self.dot.setStyleSheet(f"background: {TINT[track.kind]}; border-radius: 3px;")
        self.name_label.setText(_NAMES[track.kind])
        # Linked, it is the video's and is as loud as the file made it.
        for widget in (self.volume_label, self.slider, self.readout):
            widget.setVisible(not track.linked)
        blocked = self.slider.blockSignals(True)
        self.slider.setValue(track.volume)
        self.slider.blockSignals(blocked)
        self.readout.setText(f"{track.volume}%")
        self.mute_button.setText(tr("Unmute") if track.muted else tr("Mute"))
        self.delete_button.setText(tr("Restore") if track.deleted else tr("Delete"))

    def _on_volume(self, volume: int) -> None:
        self.readout.setText(f"{volume}%")
        self.volumeChosen.emit(volume)


def _label(weight: int, colour: str, text: str = "") -> QLabel:
    label = QLabel(text)
    label.setFont(ui_font(12, weight))
    label.setStyleSheet(f"color: {colour};")
    return label


def _button(text: str, style: str, signal: Signal) -> QPushButton:
    button = QPushButton(text)
    button.setFont(ui_font(12, 500))
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    button.setStyleSheet(style)
    button.clicked.connect(signal)
    return button
