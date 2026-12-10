"""The recording bar: its states, and what each control says in them."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QLabel, QWidget

from snipux.design import tokens
from snipux.i18n import tr
from snipux.rail import RailButton, Surface, style

from .recordingparts import LevelMeter, StatusClock, StopButton

_METER_PAD = 2


class RecordingBar(Surface):
    """What a running recording is driven from: the time, the microphone's
    level, Pause, Stop and Discard. Setting one up is the record rail's
    (`snipux.recordrail`).

    One widget in four states -- `live`, `saving`, `done` and `discarded` --
    with every control built once and shown or hidden, so that a click
    already in flight lands on the thing the user pressed.

    A window of its own, always on top and shown without taking the keyboard
    from what is being recorded; Space pauses once it has been clicked.
    """

    stopClicked = Signal()
    pauseClicked = Signal()
    discardClicked = Signal()

    LIVE = "live"
    SAVING = "saving"
    DONE = "done"
    DISCARDED = "discarded"

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        if parent is None:
            # `Tool`, not a plain top-level: without it the window manager
            # will not stage this above the overlay's fullscreen window --
            # the bar is created, placed and shown, and never seen.
            self.setWindowFlags(
                Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
                | Qt.WindowType.Tool
            )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self._state = self.LIVE
        self._paused = False
        self._can_pause = True
        self._stop_key = ""
        self._build()
        self.set_live("")

    def _build(self) -> None:
        self.clock = self.add(StatusClock(self))
        self.meter = self.add(LevelMeter(self))
        self.row.addSpacing(_METER_PAD)
        self._gap = QWidget(self)
        self._gap.setFixedSize(style.Metric.GROUP_GAP, 1)
        self.add(self._gap)
        self.pause_button = self.add(RailButton("pause", tr("Pause"), "Space", parent=self))
        self.pause_button.clicked.connect(self.pauseClicked)
        self.stop_button = self.add(StopButton(tr("Stop and save"), self))
        self.stop_button.clicked.connect(self._on_stop)
        self.summary = QLabel(self)
        self.summary.setFont(style.font(13, 400))
        self.summary.setStyleSheet(
            f"color: {style.colour('text').name()}; padding: 0 10px;"
        )
        self.summary.setFixedHeight(style.Metric.BUTTON)
        self.add(self.summary)
        self.discard_button = self.add(RailButton("trash", tr("Discard"), parent=self))
        self.discard_button.clicked.connect(self.discardClicked)

    def state(self) -> str:
        return self._state

    def clock_text(self) -> str:
        """What the clock slot reads: a time, or "Starting" between the
        Record press and the recorder actually running."""
        return self.clock.text

    def set_live(self, elapsed: str, *, size: str = "") -> None:
        """Recording. `size` is how big the file has got, which hovering the
        time says."""
        self._state = self.LIVE
        self._paused = False
        self.clock.show_time(elapsed, paused=False)
        self.clock.setToolTip(size)
        self.pause_button.set_icon("pause")
        if self._can_pause:
            self.pause_button.set_tip(tr("Pause"), "Space")
        self._show_only(
            self.clock, self.meter, self._gap, self.pause_button, self.stop_button,
            self.discard_button,
        )

    def is_paused(self) -> bool:
        """True between `set_paused` and the `set_live` that resumes."""
        return self._state == self.LIVE and self._paused

    def set_paused(self, elapsed: str, paused_for: str) -> None:
        """The clock freezes at `elapsed`, the recorded length so far, the
        meter goes flat and Pause becomes Resume. Still `LIVE`: Stop and
        Discard work as they do while recording."""
        self._paused = True
        self.clock.show_time(elapsed, paused=True)
        self.meter.set_levels(None)
        self.pause_button.set_icon("play")
        self.pause_button.set_tip(tr("Resume · {paused_for}", paused_for=paused_for), "Space")
        self.fit()

    def set_saving(self) -> None:
        """Between Stop and the file landing: the recorder is finishing the
        file and there is nothing to press. Stopping is not instant, and a
        bar still reading "0:12" with a Stop button asks for a second
        press."""
        self._say(self.SAVING, tr("Saving…"))
        self._show_only(self.summary)

    def set_done(self, summary: str) -> None:
        """What was produced, and a way to decide it was not worth keeping,
        where there is no result card to say it."""
        self._say(self.DONE, summary)
        self._show_only(self.summary, self.discard_button)

    def set_discarded(self, message: str) -> None:
        self._say(self.DISCARDED, message)
        self._show_only(self.summary)

    def _say(self, state: str, text: str) -> None:
        self._state = state
        self._paused = False
        self.clock.stop_pulsing()
        self.summary.setText(text)

    # -- sound ---------------------------------------------------------

    def set_audio(self, source: str) -> None:
        """Which sound is being recorded, which hovering the meter says."""
        labels = {identifier: label for identifier, _i, label, _n in tokens.AUDIO_SOURCES}
        labels["both"] = tr("Mic and system")
        self.meter.setToolTip(tr("Audio: {source}", source=labels.get(source, tr("Muted"))))

    def set_audio_unavailable(self, reason: str) -> None:
        self.meter.setToolTip(reason)

    def set_levels(self, levels: list[float] | None) -> None:
        """The microphone's last readings, or None for flat."""
        if self._state == self.LIVE and not self._paused:
            self.meter.set_levels(levels)

    # -- controls ------------------------------------------------------

    def set_pause_enabled(self, enabled: bool, reason: str = "") -> None:
        """Greyed with its reason where the recorder cannot pause, never
        hidden."""
        self._can_pause = enabled
        self.pause_button.setEnabled(enabled)
        if enabled:
            self.pause_button.set_tip(tr("Pause"), "Space")
        else:
            self.pause_button.set_tip(reason)

    def set_stop_key(self, key: str) -> None:
        """The global shortcut that stops it too."""
        self.stop_button.set_tip(tr("Stop and save"), key)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() != Qt.Key.Key_Space or self._state != self.LIVE:
            super().keyPressEvent(event)
            return
        if self._can_pause and not event.isAutoRepeat():
            self.pauseClicked.emit()

    def _on_stop(self) -> None:
        if self._state == self.LIVE:
            self.stopClicked.emit()

    def _show_only(self, *shown: QWidget) -> None:
        for widget in (
            self.clock, self.meter, self._gap, self.pause_button, self.stop_button,
            self.summary, self.discard_button,
        ):
            widget.setVisible(widget in shown)
        self.fit()

    def fit(self) -> None:
        """Now, not on Qt's next layout pass: the bar is centred by its
        width."""
        self.row.invalidate()
        self.row.activate()
        self.resize(self.sizeHint())
