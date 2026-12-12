"""Saving a replay: what the buffer held at the press, how much of it and of
what, joined, cut down, and put in the replays folder.

The buffer is emptied of what is saved at the moment the shortcut is
pressed, before anything is asked: a replay is what happened before the
press, not the chooser on the screen after it.
"""

from __future__ import annotations

from functools import partial
from pathlib import Path

from PySide6.QtCore import QRectF

from snipux import output, setup_desktop
from snipux.app.notices import Notices
from snipux.app.replay.buffering import Buffering
from snipux.app.replay.chooser import Choice, ReplayChooser
from snipux.app.replay.finishing import ReplayFinisher
from snipux.app.replay.landing import ReplayLanding
from snipux.capture import GeometryProvider
from snipux.i18n import tr
from snipux.replay import Joined, Snapshot

_NAME = "Replay from %Y-%m-%d %H-%M-%S"


class ReplaySaving:
    def __init__(
        self,
        buffering: Buffering,
        geometry: GeometryProvider,
        notices: Notices,
        landing: ReplayLanding,
        *,
        chooser: ReplayChooser | None = None,
        finisher: ReplayFinisher | None = None,
    ):
        self._buffering = buffering
        self._geometry = geometry
        self._notices = notices
        self._landing = landing
        self.chooser = chooser or ReplayChooser()
        self.finisher = finisher or ReplayFinisher()
        self.busy = False

    def save(self) -> None:
        """The shortcut, or the tray."""
        if not self._buffering.is_on:
            self._notices.say(tr(
                "Instant replay is off. Turn it on in Settings, under Recordings."
            ))
            return
        if self.busy:
            return
        self.busy = True
        window = self._focused_window()
        after = setup_desktop.load_replay_after()
        self._buffering.snapshot(partial(self._snapped, window, after))

    def _focused_window(self) -> QRectF | None:
        """The window that had the keyboard as the key was pressed, in
        absolute logical virtual-desktop coordinates; None where the desktop
        does not say."""
        try:
            found = self._geometry.active_window()
        except Exception:  # noqa: BLE001 - a desktop that cannot say is not an error
            return None
        return None if found is None else found[1]

    def _snapped(self, window, after: str, snapshot: Snapshot | None, error) -> None:
        if error is not None:
            self._fail(str(error))
            return
        whole = round(snapshot.total_seconds)
        if after != "ask":
            self._chosen(snapshot, window, after == "open", Choice(whole))
            return
        why_not = "" if window is not None else tr(
            "Snipux could not tell which window was in front."
        )
        self.chooser.ask(
            snapshot.total_seconds, why_not,
            partial(self._chosen, snapshot, window, False),
        )

    def _chosen(
        self, snapshot: Snapshot, window, open_it: bool, choice: Choice | None
    ) -> None:
        if choice is None or not self._buffering.is_on:
            snapshot.discard()
            self.busy = False
            return
        window = window if choice.focused_window else None
        self._buffering.join(
            snapshot, choice.seconds,
            partial(self._joined, snapshot, window, open_it, choice.seconds),
        )

    def _joined(
        self, snapshot: Snapshot, window, open_it: bool, seconds: int,
        joined: Joined | None, error,
    ) -> None:
        if error is not None:
            snapshot.discard()
            self._fail(str(error))
            return
        try:
            destination = _destination(joined.path.suffix.lstrip("."))
        except OSError as exc:
            snapshot.discard()
            self._fail(str(exc))
            return
        self.finisher.finish(
            joined, snapshot, window, destination,
            partial(self._finished, snapshot, open_it, min(seconds, snapshot.total_seconds)),
        )

    def _finished(
        self, snapshot: Snapshot, open_it: bool, seconds: float,
        path: Path | None, problem: str | None,
    ) -> None:
        snapshot.discard()
        self.busy = False
        if path is None:
            self._notices.warn(problem or tr("The replay could not be saved."))
            return
        self._landing.land(path, seconds, open_it=open_it)

    def _fail(self, problem: str) -> None:
        self.busy = False
        self._notices.warn(tr("The replay could not be saved: {problem}", problem=problem))

    def cancel(self) -> None:
        self.chooser.close()
        self.finisher.cancel()
        self.busy = False


def _destination(extension: str) -> Path:
    """A name in the replays folder nothing has yet. Raises `OSError` where
    the folder cannot be made."""
    folder = setup_desktop.load_replay_folder()
    return output._unused_path(folder, _NAME, extension, _NAME)
