"""Ending a recording: stopping it, throwing it away, or saving it because
snipux is about to go."""

from __future__ import annotations

from pathlib import Path

from snipux import log
from snipux.app.notices import Notices
from snipux.app.recorder.finished import FinishedBar
from snipux.app.recorder.gif import GifLander
from snipux.app.recorder.landing import RecordingLander
from snipux.app.recorder.live import LiveRecording
from snipux.app.recorder.parts import PartsKeeper
from snipux.app.recorder.state import ActiveRecording, RecordingState
from snipux.app.recorder.takes import DISCARDED_SUFFIX
from snipux.app.recorder.termination import TerminationWatch
from snipux.app.recorder.workers import RecorderStopper, wait_for
from snipux.i18n import tr
from snipux.recording import RecordingPartsError


class Ending:
    """`state.stopping` is checked here, at the one place a backend is
    stopped, rather than by each caller: a request that lands while another
    is unwinding -- a second press of the shortcut, the bar's Stop, Discard,
    a low-disk tick -- is a no-op, not a second `backend.stop()`."""

    def __init__(
        self,
        state: RecordingState,
        live: LiveRecording,
        finished: FinishedBar,
        lander: RecordingLander,
        gifs: GifLander,
        parts: PartsKeeper,
        termination: TerminationWatch,
        notices: Notices,
    ):
        self._state = state
        self._live = live
        self._finished = finished
        self._lander = lander
        self._gifs = gifs
        self._parts = parts
        self._termination = termination
        self._notices = notices

    def stop(self, *, reason: str | None = None) -> None:
        """Stop the recording in progress, if there is one, and land it.

        `reason` is why, when the user did not ask: it is folded into the one
        toast the landing shows, rather than a second one for the same event
        that a desktop may clip the first of. A failed stop or landing
        reports its own failure instead.
        """
        if self._state.stop_request_refused("stop"):
            return
        self._state.stopping = True
        active = self._state.active
        landed = None
        stopped = False
        try:
            # Read before the teardown clears it: the summary needs to say
            # how long the recording ran.
            elapsed = self._live.clock.elapsed_text()
            self._live.take_down(keep_bar=True)
            self._finished.show_saving()
            stopped = self._stop_backend(active)
            after = "save" if self._state.save_before_quitting else active.after
            # "gif" lands asynchronously, so it cannot hand back a path here;
            # it reports its own toast and finished bar.
            if stopped and after != "gif":
                landed = self._land(active.path, after, reason)
                if landed is not None:
                    self._lander.describe(landed, elapsed)
            self._live.report_warning()
        finally:
            # Only now: nothing this same call graph could still reach may
            # see "no recording active" while the file is still mid-move.
            self._state.ended()
            self._termination.stop()
        self._show_outcome(active, after, elapsed, landed, stopped, reason)

    def discard(self) -> None:
        """Stop the recording in progress and throw its temp file away rather
        than land it -- no move, no clipboard, and a message of its own."""
        if self._state.stop_request_refused("discard"):
            return
        self._state.stopping = True
        self._live.take_down(keep_bar=True)
        active = self._state.active
        failed = False
        try:
            # Not `stop()`: a recording made of pieces deletes them all
            # rather than joining them for the result to be deleted.
            active.backend.discard()
        except Exception as exc:  # noqa: BLE001 - reported, not swallowed
            self._notices.say(tr("Stopping the recording failed: {error}", error=exc))
            failed = True
        finally:
            self._state.ended()
            self._termination.stop()
        if self._delete_discarded(active.path) and not failed:
            self._finished.show_discarded()
        else:
            self._finished.close()

    def save_before_quitting(self) -> None:
        """Stop and save whatever is being recorded, because snipux is about
        to go. Safe to call twice.

        Not asked about: there is one sensible answer, and the process may
        be gone before a question could be. Quitting used to leave the only
        copy for the next launch to delete, and the recorder itself running
        with nothing to stop it.
        """
        if self._state.starting:
            # There is nothing to stop yet. Quitting ends the wait for it,
            # and what was asked for is acted on then.
            if self._state.pending_request != "discard":
                self._state.pending_request = "quit"
        elif self._state.stopping:
            self._state.save_before_quitting = True
        elif self._state.active is not None:
            self._state.save_before_quitting = True
            self.stop()

    def carry_out(self, request: str) -> None:
        """What was asked for while the backend was still starting."""
        if request == "discard":
            self.discard()
            return
        if request == "quit":
            self._state.save_before_quitting = True
        self.stop()

    def _stop_backend(self, active: ActiveRecording) -> bool:
        """Whether the backend stopped cleanly. One that did not gets no
        promise made about the state of its file, and what there is of it is
        kept and reported here."""
        try:
            if active.backend.stops_off_thread:
                wait_for(RecorderStopper(active.backend))
            else:
                # Windows' recorder is QObjects owned by this thread, and
                # its stop was measured at 22-49ms.
                active.backend.stop()
        except RecordingPartsError as exc:
            self._parts.keep(exc)
            return False
        except Exception as exc:  # noqa: BLE001 - reported, not swallowed
            self._lander.report_failed(
                tr("Stopping the recording failed"), exc, Path(active.path)
            )
            return False
        return True

    def _land(self, path: str, after: str, reason: str | None) -> Path | None:
        try:
            return self._lander.land(path, after, reason=reason)
        except Exception as exc:  # noqa: BLE001 - reported, not swallowed
            self._lander.report_failed(
                tr("Saving the recording failed"), exc, Path(path)
            )
            return None

    def _show_outcome(
        self,
        active: ActiveRecording,
        after: str,
        elapsed: str,
        landed: Path | None,
        stopped: bool,
        reason: str | None,
    ) -> None:
        if stopped and after == "gif":
            self._gifs.land(Path(active.path), elapsed, reason=reason)
        elif landed is None or after == "open":
            # The player/editor is already the visible completion state for
            # Open.  Leaving the compact Done bar behind it added a second
            # temporary popup whose only control could delete the file the
            # editor had just opened.
            self._finished.close()
        else:
            self._finished.show(landed, elapsed, copied=after == "instant")

    def _delete_discarded(self, path: str) -> bool:
        """Whether the file is gone; one that is not is reported here."""
        try:
            Path(path).unlink(missing_ok=True)
        except OSError as exc:
            # Windows will not delete a file its recorder still has open.
            # Marked, so the startup sweep deletes it instead of recovering
            # a take the user threw away.
            try:
                Path(f"{path}{DISCARDED_SUFFIX}").touch()
            except OSError as marker_exc:
                log.note(f"Note: {path} could not be marked discarded: {marker_exc}")
            self._notices.say(tr(
                "The discarded recording could not be removed yet ({error}). "
                "Snipux removes it the next time it starts.",
                error=exc,
            ))
            return False
        return True
