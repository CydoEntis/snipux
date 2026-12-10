"""The rail under an armed recording's region."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QWidget

from snipux.design import tokens
from snipux.i18n import tr
from snipux.rail import RailButton, Surface, style, tip_side

from .recbutton import RecButton


class RecordRail(Surface):
    """Mic, system audio, webcam, cursor, start delay, Record, then over to a
    screenshot and the way out. It reports clicks and shows what it is told.

    `side` is where it sits against the region, as `rail_position` says,
    which is what its menus and tooltips open away from.
    """

    startClicked = Signal()
    cancelClicked = Signal()
    micClicked = Signal()
    micMenuClicked = Signal()
    systemClicked = Signal()
    cameraClicked = Signal()
    cameraMenuClicked = Signal()
    cursorClicked = Signal()
    delayClicked = Signal()
    destinationClicked = Signal()
    stillsClicked = Signal()

    READY = "ready"
    COUNTING = "counting"

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.side = "below"
        self._state = self.READY
        self._delay_text = ""
        self._build_sources()
        self.cursor_button = self.add(RailButton("cursor"))
        self.delay = self.add(RailButton("timer", tr("Start delay"), menu=True))
        self.separator = self.add_separator()
        self._build_ending()
        self._connect()
        self.fit()

    def _build_sources(self) -> None:
        self.mic = RailButton("micOff", tr("Mic off"), "M", corners="left")
        self.mic_arrow = _arrow(tr("Choose microphone"))
        self._mic_pair = self.add(_pair(self.mic, self.mic_arrow))
        self.system = self.add(RailButton("speakerOff", tr("System audio off")))
        self.camera = RailButton("videoOff", tr("Webcam off"), "C", corners="left")
        self.camera_arrow = _arrow(tr("Choose camera"))
        self._camera_pair = self.add(_pair(self.camera, self.camera_arrow))

    def _build_ending(self) -> None:
        self.record = RecButton(tr("Start"), "Enter", corners="left")
        # What happens at Stop, on the far side of Record so that a press on
        # Record never lands on a menu.
        self.destination_arrow = RailButton(
            tone="stop", chevron="up", width=style.Metric.COPY_ARROW_W, corners="right"
        )
        self.add(_pair(self.record, self.destination_arrow, gap=1))
        self.stills = self.add(RailButton("shot", tr("Take a screenshot instead"), "Tab"))
        self.close_button = self.add(RailButton("close", tr("Close"), "Esc"))

    def _connect(self) -> None:
        for button, signal in (
            (self.mic, self.micClicked),
            (self.mic_arrow, self.micMenuClicked),
            (self.system, self.systemClicked),
            (self.camera, self.cameraClicked),
            (self.camera_arrow, self.cameraMenuClicked),
            (self.cursor_button, self.cursorClicked),
            (self.delay, self.delayClicked),
            (self.destination_arrow, self.destinationClicked),
            (self.stills, self.stillsClicked),
            (self.close_button, self.cancelClicked),
        ):
            button.clicked.connect(signal)
        self.record.clicked.connect(self._on_record)

    def state(self) -> str:
        return self._state

    def set_side(self, side: str) -> None:
        self.side = side
        self.tip_side = tip_side(side)

    def set_mic(self, on: bool, tip: str, reason: str = "", list_reason: str = "") -> None:
        """`reason` is why there is no sound to record, `list_reason` why
        there is no choosing between microphones."""
        _set_toggle(self.mic, on, ("mic", "micOff"), tip, "M", reason)
        why = reason or list_reason
        self.mic_arrow.setEnabled(not why)
        self.mic_arrow.set_tip(why or tr("Choose microphone"))

    def set_system(self, on: bool, reason: str = "") -> None:
        tip = tr("System audio on") if on else tr("System audio off")
        _set_toggle(self.system, on, ("speaker", "speakerOff"), tip, "", reason)

    def set_camera(self, on: bool, tip: str) -> None:
        _set_toggle(self.camera, on, ("video", "videoOff"), tip, "C", "")

    def set_cursor(self, shown: bool) -> None:
        self.cursor_button.set_on(shown)
        self.cursor_button.set_tip(tr("Cursor shown") if shown else tr("Cursor hidden"))

    def set_delay(self, delay: str) -> None:
        """One of `tokens.DELAYS`, the first of which is none."""
        self._delay_text = "" if delay == tokens.DELAYS[0] else delay
        self.delay.set_label(self._delay_text)
        self.delay.set_on(bool(self._delay_text))
        self.delay.set_tip(
            tr("Starts after {delay}", delay=self._delay_text) if self._delay_text
            else tr("Start delay")
        )
        self.record.set_label(self._delay_text or tr("Rec"))
        self.fit()

    def set_destination(self, label: str) -> None:
        self.destination_arrow.set_tip(tr("When it stops: {ending}", ending=label))

    def set_counting(self, seconds: int) -> None:
        """Nothing is left to choose: the count, and the way out."""
        self._state = self.COUNTING
        for widget in (
            self._mic_pair, self.system, self._camera_pair, self.cursor_button,
            self.delay, self.separator, self.destination_arrow, self.stills,
        ):
            widget.hide()
        self.record.set_label(tr("Starting in {seconds}", seconds=seconds))
        self.record.set_tip("")
        self.record.stand_alone()
        self.fit()

    def fit(self) -> None:
        """Take the size the buttons need now, not on Qt's next layout pass.

        Inside out: a pair keeps the size it last worked out until its own
        layout is told, and the rail would be too narrow by the difference.
        """
        for pair in (self._mic_pair, self._camera_pair, self.record.parentWidget()):
            pair.layout().invalidate()
            pair.updateGeometry()
        self.row.invalidate()
        self.row.activate()
        self.resize(self.sizeHint())

    def key(self, key: int) -> bool:
        """M and C, the rail's own keys. Says whether it took `key`."""
        button = {Qt.Key.Key_M: self.mic, Qt.Key.Key_C: self.camera}.get(key)
        if button is None or self._state != self.READY:
            return False
        if button.isEnabled():
            button.click()
        return True

    def _on_record(self) -> None:
        if self._state == self.READY:
            self.startClicked.emit()


def _arrow(tip: str) -> RailButton:
    return RailButton(
        tip=tip, chevron="up", width=style.Metric.SPLIT_ARROW_W, corners="right"
    )


def _pair(first: RailButton, second: RailButton, *, gap: int = 0) -> QWidget:
    """A button and its arrow, closer together than two buttons."""
    pair = QWidget()
    row = QHBoxLayout(pair)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(gap)
    row.addWidget(first)
    row.addWidget(second)
    return pair


def _set_toggle(
    button: RailButton, on: bool, icons: tuple[str, str], tip: str, key: str, reason: str
) -> None:
    button.setEnabled(not reason)
    button.set_on(on and not reason)
    button.set_icon(icons[0] if on and not reason else icons[1])
    button.set_tip(reason or tip, "" if reason else key)
