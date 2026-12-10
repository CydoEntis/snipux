"""The bar: play, step, the time, sound, loop and speed."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QPainter, QPainterPath
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from ...design import tokens
from ...winchrome import mono_font
from ...annotate.colours import rgba
from ..times import format_clock, format_timecode
from .button import BarButton
from ...i18n import tr

_M = tokens.PlayerMetric
_C = tokens.PlayerColor


class _Separator(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedWidth(11)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(
            QRectF(5, (self.height() - 20) / 2, 1, 20), rgba(_C.BAR_SEP, 0.12)
        )
        painter.end()


class TransportBar(QWidget):
    """The 42px shell that floats over the canvas bottom.

    Same shape as the annotate bar in the image editor so that someone who
    has used that recognises this instantly -- the handoff is explicit that
    only the middle of the window should feel new.
    """

    play_toggled = Signal()
    stepped = Signal(int)
    mute_toggled = Signal()
    loop_toggled = Signal()
    speed_requested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedHeight(_M.BAR_H)
        self._make_controls()

        row = QHBoxLayout(self)
        row.setContentsMargins(_M.BAR_PAD, _M.BAR_PAD, _M.BAR_PAD, _M.BAR_PAD)
        row.setSpacing(_M.BAR_GAP)
        for control in (
            self.play_button, self.back_button, self.forward_button, _Separator(),
            self.time_label, _Separator(),
            self.mute_button, self.loop_button, self.speed_button,
        ):
            row.addWidget(control)

    def _make_controls(self) -> None:
        # Play is the only pre-lit control: it is what the bar is for, and
        # a bar of uniformly idle buttons gives the eye nowhere to land.
        self.play_button = BarButton("play", tone="on")
        self.play_button.clicked.connect(self.play_toggled)
        self.back_button = BarButton("chevron", rotate=90)
        self.back_button.clicked.connect(self._step_back)
        self.forward_button = BarButton("chevron", rotate=-90)
        self.forward_button.clicked.connect(self._step_forward)

        self.time_label = QLabel("00:00.00 / 00:00")
        self.time_label.setFont(mono_font(12, 500))
        self.time_label.setStyleSheet(f"color: {_C.TIME_FG}; background: transparent;")

        self.mute_button = BarButton("speaker")
        self.mute_button.clicked.connect(self.mute_toggled)
        # Loop starts on: you are judging a short clip, and a clip that
        # stops dead after two seconds cannot be judged.
        self.loop_button = BarButton("redo", text=tr("Loop"), tone="accent")
        self.loop_button.clicked.connect(self.loop_toggled)
        self.speed_button = BarButton(None, text="1×", caret=True)
        self.speed_button.clicked.connect(self.speed_requested)

    def _step_back(self) -> None:
        self.stepped.emit(-1)

    def _step_forward(self) -> None:
        self.stepped.emit(1)

    # -- what it shows --------------------------------------------------

    def show_playing(self, playing: bool) -> None:
        self.play_button.set_glyph("pause" if playing else "play")

    def show_time(self, within: float, kept: float) -> None:
        self.time_label.setText(f"{format_timecode(within)} / {format_clock(kept)}")

    def show_muted(self, muted: bool) -> None:
        self.mute_button.set_glyph("mute" if muted else "speaker")
        self.mute_button.set_tone("danger" if muted else "idle")
        self.mute_button.setToolTip(
            tr("Unmute — the export keeps audio (M)")
            if muted
            else tr("Mute — the export drops the audio track (M)")
        )

    def show_looping(self, looping: bool) -> None:
        self.loop_button.set_tone("accent" if looping else "idle")

    def show_speed(self, speed: str) -> None:
        self.speed_button.set_text(f"{speed}×")
        self.speed_button.set_tone("idle" if speed == "1" else "accent")

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        body = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        path = QPainterPath()
        path.addRoundedRect(body, _M.BAR_RADIUS, _M.BAR_RADIUS)
        painter.fillPath(path, rgba(_C.BAR_BG, 0.94))
        painter.setPen(rgba(_C.BAR_BORDER, 0.10))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        painter.end()
