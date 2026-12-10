"""The recording bar: its states, and what each control says in them."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

from snipux.design import tokens
from snipux.i18n import tr

from .recordingcontrols import RecordingControls


class RecordingBar(RecordingControls):
    """What a running recording is driven from, stages 5 and 6 of the flow.
    Setting one up is the record rail's (`snipux.recordrail`).

    Three states on one widget -- `live`, `saving`, `done` -- and every
    control for all of them is built once (`RecordingControls`) and then
    shown or hidden. Rebuilding the layout per state would change the bar's
    width and therefore move both its edges, which rule 1 of this package
    forbids; it is also what makes a control's identity survive a state
    change, so a click already in flight lands on the thing the user
    pressed.

    **Pause** (#87) is a control on the `live` state, beside Stop, that
    always names what a click does next -- "Pause", then "Resume · 0:12"
    once paused. Whether the active backend can honour it at all is
    `RecordingBackend.can_pause`; where it can't, the control stays visible
    and greyed with its reason (`set_pause_enabled`/`pause_control`).
    """

    stopClicked = Signal()
    pauseClicked = Signal()
    discardClicked = Signal()

    LIVE = "live"
    SAVING = "saving"
    DONE = "done"

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._state = self.LIVE
        self._paused = False
        self._action.clicked.connect(self._on_action)
        self._pause.clicked.connect(self.pauseClicked)
        self._discard.clicked.connect(self.discardClicked)
        self.set_live("")

    def state(self) -> str:
        return self._state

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
        self._show_only(("action", "clock", "pause", "audio", *(["summary"] if size else [])))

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
        self._show_only(("summary",))

    def set_done(self, summary: str) -> None:
        """Stage 6: what was produced, and a way to decide it was not worth
        keeping. The destination was chosen before recording, so the file
        has already landed.
        """
        self._state = self.DONE
        self._summary.setText(summary)
        self._clock.set_wash(None)
        self._show_only(("summary", "discard"))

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

    def audio_control(self) -> QWidget:
        """The audio button itself, so a caller can hang the platform's own
        reason on it as a tooltip. Handed out rather than taking the string
        here because *why* a platform cannot record audio is the platform's
        sentence to write, not this widget's.
        """
        return self._audio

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
        if self._state == self.LIVE:
            self.stopClicked.emit()

    def _is_filming(self) -> bool:
        return self._state == self.LIVE and not self._paused
