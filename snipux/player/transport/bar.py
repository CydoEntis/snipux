"""The row over the timeline: playing it, the effects, and how long it will
be."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from ...annotate import RowButton
from ...i18n import tr
from ...winchrome import ui_font
from ..times import format_tenths
from .button import BarButton
from .readout import FinalReadout

# What the readout needs to say its length without losing the end of it.
_LABELLED_FROM = 640


class TransportBar(QWidget):
    play_toggled = Signal()
    loop_toggled = Signal()
    speed_requested = Signal()
    effects_toggled = Signal()
    draw_toggled = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._make_playing()
        self._make_editing()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        for control in (self.play_button, self.time_label, self.speed_button,
                        self.loop_button, self.effects_button, self.draw_button,
                        self.more_button, self.cut_button, self.hide_button):
            row.addWidget(control)
        row.addStretch(1)
        row.addWidget(self.readout)
        row.addWidget(self.reset_button)

    def _make_playing(self) -> None:
        self.play_button = BarButton("play")
        self.play_button.setToolTip(tr("Play or pause (Space)"))
        self.play_button.clicked.connect(self.play_toggled)
        self.time_label = QLabel()
        self.time_label.setFont(ui_font(13, 500))
        self.time_label.setStyleSheet("color: #e6e7e9; border: none;")
        self.speed_button = BarButton(None, text="1×")
        self.speed_button.setToolTip(tr("How fast to watch it. What is exported stays as it is"))
        self.speed_button.clicked.connect(self.speed_requested)
        # Loop starts on: you are judging a short clip, and a clip that
        # stops dead after two seconds cannot be judged.
        self.loop_button = BarButton("redo", tone="accent")
        self.loop_button.setToolTip(tr("Loop (Shift+L)"))
        self.loop_button.clicked.connect(self.loop_toggled)

    def _make_editing(self) -> None:
        self.effects_button = BarButton("sparkle", text=tr("Effects"), tone="outlined")
        self.effects_button.setToolTip(tr("Effects: cut, speed, slow motion, zoom, hide"))
        self.effects_button.clicked.connect(self.effects_toggled)
        self.draw_button = BarButton("pen", tone="bare")
        self.draw_button.setToolTip(tr("Draw on the recording"))
        self.draw_button.clicked.connect(self.draw_toggled)
        # Each says what finishes it while a cut or a faster stretch is
        # half made.
        self.more_button = RowButton(tr("More…"), fits=tr("Faster to here"))
        self.more_button.setToolTip(tr("Trim at the playhead, cut silence, clicks and more"))
        self.cut_button = RowButton(tr("Cut to here"), "X")
        self.cut_button.hide()
        self.hide_button = RowButton(tr("Hide sensitive"), fits=tr("Stop checking"))
        self.hide_button.hide()
        self.readout = FinalReadout()
        self.reset_button = RowButton(tr("Reset"), "", flat=True)

    # -- what it shows --------------------------------------------------

    def show_playing(self, playing: bool) -> None:
        self.play_button.set_glyph("pause" if playing else "play")

    def show_time(self, within: float, kept: float) -> None:
        self.time_label.setText(f"{format_tenths(within)} / {format_tenths(kept)}")

    def show_looping(self, looping: bool) -> None:
        self.loop_button.set_tone("accent" if looping else "bare")

    def show_speed(self, speed: str) -> None:
        self.speed_button.set_text(f"{speed}×")
        self.speed_button.set_tone("idle" if speed == "1" else "accent")

    def show_effects(self, count: int, shelf_open: bool) -> None:
        name = tr("Effects")
        self.effects_button.set_text(f"{name}  {count}" if count else name)
        self.effects_button.set_tone("lit" if shelf_open else "outlined")

    def show_drawing(self, drawing: bool) -> None:
        self.draw_button.set_tone("accent" if drawing else "bare")

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.readout.setVisible(self.width() >= _LABELLED_FROM)

    def mousePressEvent(self, event) -> None:
        event.setAccepted(event.button() == Qt.MouseButton.LeftButton)
