"""The recording bar: its states, and what each control says in them."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

from snipux.design import tokens
from snipux.i18n import tr

from .recordingcontrols import RecordingControls


class RecordingBar(RecordingControls):
    """The recording side of the flow, stages 3b through 6.

    Five states on one widget -- `ready`, `counting`, `live`, `saving`,
    `done` -- and every control for all of them is built once
    (`RecordingControls`) and then shown or hidden. Rebuilding the layout per
    state would change the bar's width and therefore move both its edges,
    which rule 1 of this package forbids; it is also what makes a control's
    identity survive a state change, so a click already in flight lands on
    the thing the user pressed.

    One control the handoff specifies is deliberately absent by default,
    per docs/design/flow/divergences.md 5: the `done` state's destination
    button. The destination is chosen before recording, so the file lands on
    Stop; `set_done(destination=...)` puts the button back for a caller that
    wires it.

    **Pause** (#87) is built: a control on the `live` state, beside
    Stop, that always names what a click does next -- "Pause", then
    "Resume · 0:12" once paused. Whether the active backend can honour it
    at all is `RecordingBackend.can_pause`, a capability the backend
    declares rather than this widget guessing; where it can't, the control
    stays visible and greyed with its reason
    (`set_pause_enabled`/`pause_control`), the same "an option that cannot
    work says why" rule `_audio` already follows for GNOME's missing audio
    route.
    """

    startClicked = Signal()
    # The ready stage's destination chip: offer the other endings.
    destinationMenuRequested = Signal()
    cancelClicked = Signal()
    stopClicked = Signal()
    pauseClicked = Signal()
    audioClicked = Signal()
    cameraClicked = Signal()
    delayClicked = Signal()
    destinationClicked = Signal()
    discardClicked = Signal()

    READY = "ready"
    COUNTING = "counting"
    LIVE = "live"
    SAVING = "saving"
    DONE = "done"

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._state = self.READY
        self._paused = False
        self._delay_available = True
        self._destination = tokens.RECORD_AFTER_DEFAULT
        self._action.clicked.connect(self._on_action)
        for control, signal in (
            (self._pause, self.pauseClicked),
            (self._destination_chip, self.destinationMenuRequested),
            (self._audio, self.audioClicked),
            (self._camera, self.cameraClicked),
            (self._delay, self.delayClicked),
            (self._cancel, self.cancelClicked),
            (self._discard, self.discardClicked),
        ):
            control.clicked.connect(signal)
        self.set_ready()

    # -- state ---------------------------------------------------------
    def state(self) -> str:
        return self._state

    def set_ready(self) -> None:
        """Stage 3b. The one stage where the selection can still be resized,
        which is why the hint says so and why Record is the only accent.
        """
        self._state = self.READY
        self._action.set_label(tr("Record"), shortcut="", glyph="circle")
        self._audio.set_readout(False)
        self._action.setToolTip(tr("Start recording — Enter"))
        self._action.set_tone("accent")
        self._show("action", "destination", "audio", "camera", "delay", "cancel")

    def set_counting(self, seconds: int) -> None:
        """Stage 4. The numeral itself goes inside the region -- see
        `CountdownNumeral` -- so the bar reduces to an armed pill and a way
        out, and nothing here restates the count.
        """
        self._state = self.COUNTING
        self._action.set_label(
            tr("Starting in {seconds}", seconds=seconds), shortcut="", glyph="circle"
        )
        self._action.setToolTip("")
        self._action.set_tone("accent")
        self._show("action", "cancel")

    def clock_text(self) -> str:
        """What the clock slot currently reads.

        It does not always hold a clock -- it carries "Starting" between the
        Start press and the recorder actually running -- so the accessor is
        named for the slot rather than for the number usually in it.
        """
        return self._clock.text()

    def set_live(self, elapsed: str, *, size: str = "") -> None:
        """Stage 5. The clock leads, then Stop.

        The clock leads, which is the handoff's own layout here and the one
        place the bar departs from rule 3's "action at the left end". The
        departure costs nothing because the clock is mono -- 0:09 and 0:10
        are the same width, so Stop does not shuffle sideways every second;
        it moves once, when the recording passes ten minutes.
        """
        self._state = self.LIVE
        self._paused = False
        self._clock.setText(elapsed)
        self._clock.set_wash("REC_WASH")
        self._summary.setText(size)
        self._action.set_label(tr("Stop"), shortcut="", glyph="square")
        self._action.setToolTip("")
        self._action.set_tone("rec")
        # Whether this call is a fresh start or a resume from `set_paused`,
        # "recording" always means the Pause control offers to pause --
        # resuming through `set_live` rather than a dedicated method is
        # what makes several pause/resume cycles just work.
        self._pause.set_content("pause", tr("Pause"))
        # What is being recorded, not a choice: the source is read when the
        # recorder starts, so a menu here would change nothing it records.
        self._audio.set_readout(True)
        self._show("action", "clock", "pause", "audio", *(["summary"] if size else []))

    def is_paused(self) -> bool:
        """True between `set_paused` and the `set_live` that resumes."""
        return self._state == self.LIVE and self._paused

    def set_paused(self, elapsed: str, paused_for: str) -> None:
        """The `live` state's paused sub-state: the clock freezes at
        `elapsed` -- the recorded length so far, paused time already
        excluded -- and the Pause control becomes Resume, growing by
        `paused_for` so the user can see how long the pause itself has
        run. Still `LIVE`: Stop and Discard work exactly as they do while
        recording, per the class docstring.
        """
        # Red is the one colour that says "live" here, and a paused
        # recording is not being filmed. The bar used to keep its red
        # border and red clock through a pause, so the only sign of one was
        # the word on the button.
        self._paused = True
        self._clock.setText(elapsed)
        self._clock.set_wash(None)
        self._pause.set_content("play", tr("Resume · {paused_for}", paused_for=paused_for))
        self.update()

    def set_saving(self) -> None:
        """Between Stop and the file landing: the recorder is finishing the
        file and there is nothing to press.

        Not in the handoff, which goes from stage 5 straight to 6. Stopping
        is not instant -- a paused GNOME recording is joined with ffmpeg
        first, and a recorder that will not finish is waited on for
        seconds -- and through all of it the bar read "0:12 Stop", which
        asks for a second press. No Stop and no Discard here: the first is
        already happening and the second would race it.
        """
        self._state = self.SAVING
        self._paused = False
        self._summary.setText(tr("Saving…"))
        self._clock.set_wash(None)
        self._show("summary")

    def set_done(self, summary: str, *, destination: str | None = None) -> None:
        """Stage 6: what was produced, and a way to decide it was not worth
        keeping.

        `destination is None` -- the shipped shape -- shows the summary and
        Discard alone, because the file has already landed and there is
        nothing left to confirm. Passing one puts it back as an accent
        action, which is the handoff's own stage 6; do not pass one without
        wiring `destinationClicked`, or the bar grows exactly the
        visibly-enabled control doing nothing that this design exists to
        remove.
        """
        self._state = self.DONE
        if destination is not None:
            # No glyph: the destination is a word, and a record dot beside
            # "Copy" would say the recording is still running.
            self._action.set_label(destination, shortcut="↵", glyph=None)
            self._action.set_tone("accent")
        self._summary.setText(summary)
        self._clock.set_wash(None)
        self._show(*(["action"] if destination is not None else []), "summary", "discard")

    # -- destination -------------------------------------------------
    def set_destination(self, destination: str) -> None:
        """Name what Stop will do on the destination chip -- one of
        `tokens.RECORD_DESTINATIONS`' ids, or the default for anything
        else. The bar only says it; the caller owns what the menu offers.
        """
        rows = {
            identifier: (glyph, label)
            for identifier, glyph, label, _note in tokens.RECORD_DESTINATIONS
        }
        if destination not in rows:
            destination = tokens.RECORD_AFTER_DEFAULT
        self._destination = destination
        self._destination_chip.set_content(*rows[destination])
        self.adjustSize()

    def destination(self) -> str:
        return self._destination

    def destination_control(self) -> QWidget:
        """The destination chip, for its menu to anchor against."""
        return self._destination_chip

    # -- audio ---------------------------------------------------------
    def set_audio(self, source: str) -> None:
        """Reflect the chosen source. The bar renders it; whether a source is
        even offerable is the platform's business, not this widget's.
        """
        sources = {
            identifier: (icon, label)
            for identifier, icon, label, _note in tokens.AUDIO_SOURCES
        }
        sources["both"] = ("mic", tr("Mic and system"))
        icon, label = sources.get(source, ("mute", tr("Muted")))
        self._audio.set_icon(icon)
        self._audio.setToolTip(tr("Audio: {source}", source=label))

    def set_audio_enabled(self, enabled: bool) -> None:
        self._audio.set_enabled(enabled)

    # -- camera --------------------------------------------------------
    def set_camera(self, label: str, *, on: bool) -> None:
        """Say whether the camera bubble is on, and `label`, which camera
        or why not, in the tooltip."""
        self._camera.set_icon("camcorder" if on else "camcorderOff")
        self._camera.setToolTip(tr("Camera: {camera}", camera=label))

    def camera_control(self) -> QWidget:
        """The camera button, for its menu to anchor against."""
        return self._camera

    def delay_control(self) -> QWidget:
        """The delay button, for a menu to anchor itself against."""
        return self._delay

    def set_delay(self, delay: str) -> None:
        """Show the countdown Record will start with -- one of
        `tokens.DELAYS`, the first of which is none and shows nothing.
        """
        self._delay.set_value("" if delay == tokens.DELAYS[0] else delay)
        self.adjustSize()

    def audio_control(self) -> QWidget:
        """The audio button itself, so a caller can hang the platform's own
        reason on it as a tooltip. Handed out rather than taking the string
        here because *why* a platform cannot record audio is the platform's
        sentence to write, not this widget's.
        """
        return self._audio

    def set_delay_available(self, available: bool) -> None:
        """Show or hide the delay control.

        Hidden while it has no menu to open. The handoff puts a delay
        dropdown in this bar precisely because the stage without one had "a
        visibly-enabled control doing nothing", so shipping an inert one
        here would reintroduce that bug under a new name.
        """
        self._delay_available = available
        # Re-applied, so a change in what is available takes effect without
        # the caller re-entering the state.
        self._show(*self._shown)

    # -- pause -----------------------------------------------------------
    def set_pause_enabled(self, enabled: bool) -> None:
        """Grey the Pause control, or restore it -- never hide it.

        Whether a click can do anything is `RecordingBackend.can_pause`,
        answered fresh for the backend that actually started this
        recording, the same "the bar renders it, the caller decides it"
        split `set_audio_enabled` already draws for GNOME's missing audio
        route.
        """
        self._pause.set_enabled(enabled)

    def pause_control(self) -> QWidget:
        """The Pause/Resume button itself, so a caller can hang the
        backend's own `pause_unavailable_reason()` on it as a tooltip --
        the same handoff-out `audio_control()` already does for why
        audio is unavailable.
        """
        return self._pause

    # -- internals -----------------------------------------------------
    def _on_action(self) -> None:
        if self._state == self.READY:
            self.startClicked.emit()
        elif self._state == self.LIVE:
            self.stopClicked.emit()
        elif self._state == self.DONE:
            self.destinationClicked.emit()
        # COUNTING's action is the armed pill: it reports nothing, because
        # the only thing to do during a countdown is cancel, and Cancel is
        # its own control rather than a second meaning for this one.

    def _show(self, *names: str) -> None:
        self._shown = names
        self._show_only(
            name for name in names if name != "delay" or self._delay_available
        )

    def _is_filming(self) -> bool:
        return self._state == self.LIVE and not self._paused
