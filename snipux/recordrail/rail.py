"""The rail under an armed recording's region."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QWidget

from snipux.design import tokens
from snipux.i18n import tr
from snipux.rail import RailButton, Surface, style, tip_side

from .recbutton import RecButton

_PILL_GAP = 2


class RecordRail(Surface):
    """Mic, system audio, webcam, mouse, start delay and Record. It reports
    what was asked for and shows what it is told.

    A click on the microphone, the webcam or the delay asks for its menu;
    their keys switch them straight off and on. The way to a screenshot and
    the way out are the top bar's, with S and Esc.

    `side` is where it sits against the region, as `rail_position` says,
    which is what its menus open away from.
    """

    startClicked = Signal()
    micToggled = Signal()
    micMenuClicked = Signal()
    systemClicked = Signal()
    cameraToggled = Signal()
    cameraMenuClicked = Signal()
    mouseClicked = Signal()
    delayClicked = Signal()
    destinationClicked = Signal()
    stillsRequested = Signal()
    # Esc while it counts down: back to choosing.
    countStopped = Signal()

    READY = "ready"
    COUNTING = "counting"

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.side = "below"
        self._state = self.READY
        self.mic = self.add(RailButton("micOff", tr("Mic off"), "M", menu=True))
        self.system = self.add(RailButton("speakerOff", tr("System audio off"), "A"))
        self.camera = self.add(RailButton("videoOff", tr("Webcam off"), "W", menu=True))
        # With its word: an arrow alone was not found by the one who made it.
        self.mouse = self.add(RailButton("mouse", tr("Mouse is recorded"), "P", label=tr("Mouse")))
        self.delay = self.add(RailButton("timer", tr("Start delay"), menu=True))
        self.add_gap(style.Metric.GROUP_GAP + _PILL_GAP)
        self._build_ending()
        self._connect()
        self.fit()

    def _build_ending(self) -> None:
        self.record = RecButton(tr("Start recording"), "Enter", corners="left")
        # What happens at Stop, on the far side of Record so that a press on
        # Record never lands on a menu.
        self.destination_arrow = RailButton(
            tone="stop", chevron="right", width=style.Metric.COPY_ARROW_W, corners="right"
        )
        self._pill = QWidget()
        row = QHBoxLayout(self._pill)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self.record)
        row.addWidget(self.destination_arrow)
        self.add(self._pill)

    def _connect(self) -> None:
        for button, signal in (
            (self.mic, self.micMenuClicked),
            (self.system, self.systemClicked),
            (self.camera, self.cameraMenuClicked),
            (self.mouse, self.mouseClicked),
            (self.delay, self.delayClicked),
            (self.destination_arrow, self.destinationClicked),
        ):
            button.clicked.connect(signal)
        self.record.clicked.connect(self._on_record)

    def state(self) -> str:
        return self._state

    def set_side(self, side: str) -> None:
        self.side = side
        self.tip_side = tip_side(side)

    def set_mic(self, on: bool, tip: str, reason: str = "") -> None:
        """`reason` is why there is no sound to record."""
        on = on and not reason
        self.mic.setEnabled(not reason)
        self.mic.set_off(not on)
        self.mic.set_icon("mic" if on else "micOff")
        self.mic.set_tip(reason or tip, "" if reason else "M")

    def set_system(self, on: bool, reason: str = "") -> None:
        tip = tr("System audio on") if on and not reason else tr("System audio off")
        _set_switch(self.system, on, ("speaker", "speakerOff"), tip, "A", reason)

    def set_camera(self, on: bool, tip: str) -> None:
        # The one that takes the accent: a camera left on is seen by others.
        self.camera.set_on(on)
        _set_switch(self.camera, on, ("video", "videoOff"), tip, "W", "")

    def set_mouse(self, on: bool, reason: str = "") -> None:
        """`reason` is why this computer leaves no choice."""
        tip = tr("Mouse is recorded") if on else tr("Mouse is not recorded")
        _set_switch(self.mouse, on, ("mouse", "mouseOff"), tip, "P", reason)

    def set_delay(self, delay: str) -> None:
        """One of `tokens.DELAYS`, the first of which is none."""
        text = "" if delay == tokens.DELAYS[0] else delay
        self.delay.set_badge(text.rstrip("s"))
        self.delay.set_tip(
            tr("Starts after {delay}", delay=text) if text else tr("Start delay")
        )

    def set_destination(self, label: str) -> None:
        self.destination_arrow.set_tip(tr("When it stops: {ending}", ending=label))

    def set_counting(self, seconds: int) -> None:
        """Nothing is left to choose: the rail is away while the number in the
        region counts."""
        self._state = self.COUNTING
        self.hide()

    def set_ready(self) -> None:
        self._state = self.READY
        self.show()

    def stop_count(self) -> None:
        if self._state == self.COUNTING:
            self.countStopped.emit()

    def fit(self) -> None:
        """Take the size the buttons need now, not on Qt's next layout pass.

        Inside out: the pill keeps the size it last worked out until its own
        layout is told, and the rail would be too narrow by the difference.
        """
        self._pill.layout().invalidate()
        self._pill.updateGeometry()
        self.row.invalidate()
        self.row.activate()
        self.resize(self.sizeHint())

    def key(self, key: int) -> bool:
        """M, A, W, P and S, the rail's own keys. Says whether it took `key`."""
        actions = {
            Qt.Key.Key_M: (self.mic, self.micToggled),
            Qt.Key.Key_A: (self.system, self.systemClicked),
            Qt.Key.Key_W: (self.camera, self.cameraToggled),
            Qt.Key.Key_P: (self.mouse, self.mouseClicked),
            Qt.Key.Key_S: (None, self.stillsRequested),
        }
        if key not in actions or self._state != self.READY:
            return False
        button, signal = actions[key]
        if button is None or button.isEnabled():
            signal.emit()
        return True

    def _on_record(self) -> None:
        if self._state == self.READY:
            self.startClicked.emit()


def _set_switch(
    button: RailButton, on: bool, icons: tuple[str, str], tip: str, key: str, reason: str
) -> None:
    on = on and not reason
    button.setEnabled(not reason)
    button.set_off(not on)
    button.set_icon(icons[0] if on else icons[1])
    button.set_tip(reason or tip, "" if reason else key)
