"""What a recording is up to, shared by the steps that take it through."""

from __future__ import annotations

from dataclasses import dataclass
from typing import NamedTuple

from PySide6.QtCore import QRectF

from snipux.recording import RecordingBackend


class ArmedRecording(NamedTuple):
    """Chosen but not started: what the bar offers Record for. `rect` is
    absolute logical virtual-desktop coordinates, or None for everything."""

    rect: QRectF | None
    delay: str
    after: str
    path: str


class ActiveRecording(NamedTuple):
    """One a backend is really running, writing to `path`."""

    backend: RecordingBackend
    path: str
    after: str


@dataclass
class RecordingState:
    """`armed` and `active` are deliberately separate: keeping "chosen" and
    "running" in one place is what made committing a selection and beginning
    to record the same instant."""

    armed: ArmedRecording | None = None
    active: ActiveRecording | None = None
    # True only while a backend's blocking start() is in flight on a worker
    # thread. The UI is live during that -- which is the whole point -- so
    # anything reachable in half a second has to know there is a recording
    # that has been asked for but does not yet exist.
    starting: bool = False
    # What the user asked for meanwhile: "stop", "discard" or "quit".
    pending_request: str | None = None
    # True for the whole of a stop or a discard, not just around the
    # backend's own -- `WindowsRecorderBackend.stop()` pumps events while it
    # blocks, which can dispatch a second `WM_HOTKEY` or a duplicate click on
    # the bar and re-enter before the first has finished.
    stopping: bool = False
    # The app is leaving, so what is being recorded must be saved and nothing
    # else: a clipboard, a player or a conversion would not outlive it.
    save_before_quitting: bool = False

    @property
    def is_running(self) -> bool:
        return self.starting or self.stopping or self.active is not None

    @property
    def wants_the_bar(self) -> bool:
        """Whether the bar describes a recording still to come or under way,
        rather than one already over."""
        return self.armed is not None or self.active is not None or self.starting

    def stop_request_refused(self, request: str) -> bool:
        """Whether a stop or discard has nothing to do right now. Asked for
        during start-up it is remembered, and acted on the moment there is
        something to act on: dropping it would make Stop do nothing at the
        one time a user is most likely to press it, having just watched half
        a second go by."""
        if self.starting:
            self.pending_request = request
            return True
        return self.stopping or self.active is None

    def ended(self) -> None:
        """Reset whatever happened. Left set by an exception, these made every
        later press of the shortcut do nothing until snipux was restarted."""
        self.active = None
        self.stopping = False
        self.save_before_quitting = False
