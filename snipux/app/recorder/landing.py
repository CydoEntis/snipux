"""Where a finished recording's file goes."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING

from snipux import design, output, setup_desktop
from snipux.app.editors import EditorWindows
from snipux.app.notices import Notices
from snipux.app.recents.saves import RecentSaves
from snipux.app.recorder import takes
from snipux.app.recorder.taps import TapWatch
from snipux.i18n import tr

if TYPE_CHECKING:
    from snipux.app.recorder.finished import TakeCard


def finish_recording(path: Path, after: str) -> None:
    """Carry out whichever of recording's two destinations `after` names.

    The backends behind `platform.current.build_recording_registry()`
    already write straight to `path` while recording runs, so by the time
    this is called the file exists on disk either way -- there is no
    flatten-then-write step here the way stills has. "Instant" copies the
    finished file; "Save" is a no-op, because the file is already where it
    needs to be.

    Written as "only 'instant' acts" rather than "only 'save' is inert" so
    that a third destination added later stays inert here by default
    instead of silently being treated as a copy. "open" is inert for
    exactly that reason: it lands the file the way "save" does and the
    window is opened by `RecordingLander`.
    """
    if after == "instant":
        output.copy_file_to_clipboard(path)


class RecordingLander:
    """Saves or copies a just-stopped recording, and says where it is --
    including when neither went as it was meant to."""

    def __init__(
        self,
        notices: Notices,
        saves: RecentSaves,
        editors: EditorWindows,
        taps: TapWatch,
    ):
        self._notices = notices
        self._saves = saves
        self._editors = editors
        self._taps = taps
        # Given once the app has somewhere to show cards.
        self.card: TakeCard | None = None

    def land(self, path: str, after: str, *, reason: str | None = None) -> Path:
        """Carry out whichever destination `after` names for the recording at
        its temp `path`, and return where the file is now.

        **Save** and **Open** move into recording's own folder under its own
        filename pattern, not the stills ones. **Instant** copies and keeps
        nothing in the recordings folder: copy means the clipboard, and a
        file the user was never told about is not that.

        `reason` is why the recording ended when the user did not end it --
        folded into the one toast this shows, rather than a second
        notification for the same event.

        Only for a recording whose backend has stopped without raising.
        Raises `OSError` uncaught, leaving the recording whole at `path`: a
        move into a nearly-full save folder is exactly the failure the caller
        has to report.
        """
        if after == "instant":
            return self._copy(Path(path), reason)

        # The extension comes from the file that actually exists rather
        # than a fixed "mp4": the backend chose the container (GNOME writes
        # WebM whatever path it was handed), and landing VP8 under a .mp4
        # name misreports it to every player and file manager downstream.
        extension = Path(path).suffix.lstrip(".") or "mp4"
        destination = takes.unused_recording_path(
            setup_desktop.load_recording_folder(), extension
        )
        takes.move_whole(Path(path), destination)
        finish_recording(destination, after)
        self._saves.add(destination)
        # Before anything that opens it, and asks for them.
        self._taps.keep(destination)
        if after == "open":
            self._editors.open_player(destination)
            if reason is None and self.card is not None and self.card.show_opened(destination):
                return destination
        self.say_saved(destination, reason)
        return destination

    def describe(self, landed: Path, elapsed: str) -> None:
        """What Recents shows of it besides its file."""
        self._saves.describe(
            landed, window=self._saves.recording_window, duration=elapsed
        )

    def say_saved(self, destination: Path, reason: str | None) -> None:
        """Unless the result card is about to say so. Why it ended is said
        either way."""
        if reason is not None:
            self._notices.say(f"{reason} " + tr("Saved to {file}", file=destination))
        elif not self._card_will_say():
            self._notices.confirm(tr("Recording saved to {file}", file=destination))

    def _card_will_say(self) -> bool:
        return self.card is not None and self.card.available()

    def report_failed(self, what: str, exc: object, path: Path) -> None:
        """Say a recording went wrong and where what there is of it is now.

        Both halves: a message without a path left the user with a
        recording they could not find, in a folder that was emptied the
        next time snipux started.
        """
        kept = takes.keep_take(path)
        if kept is None:
            self._notices.say(f"{what}: {exc}")
            return
        self._saves.add(kept)
        self._notices.say(f"{what}: {exc}. " + tr("What was recorded is at {path}", path=kept))

    def _copy(self, taken: Path, reason: str | None) -> Path:
        """The file stays under the temp dir: `copy_file_to_clipboard` puts a
        *reference* on the clipboard, not the video's bytes, so deleting it
        would leave a clipboard entry that pastes nothing. It is moved aside
        there, which is how the next launch knows to delete it rather than
        recover it as a recording that was lost.

        Returned for the same reason a saved one is: the finished bar has to
        be able to say how big it was and offer to bin it.
        """
        path = takes.move_aside_for_clipboard(taken)
        self._taps.keep(path)
        try:
            finish_recording(path, "instant")
        except Exception:
            # Where the caller looks for a recording that did not land.
            if path != taken:
                os.replace(path, taken)
            raise
        # The recording wording, not the stills one (locked capture-flow
        # handoff): a video goes on the clipboard as a file *reference*,
        # so it pastes into a file manager, a chat or an upload field and
        # does nothing at all in an image editor or a text box. "Copied
        # to the clipboard" is true and tells the user nothing about
        # which of those will work -- it is what produced "looks like its
        # in my clip board but its hard to know that".
        copied = design.tokens.DESTINATION_WORDING["instant"]["record"][2]
        if reason is not None:
            self._notices.say(f"{reason} {copied}.")
        elif not self._card_will_say():
            self._notices.confirm(f"{copied}.")
        return path
