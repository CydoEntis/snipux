"""Asking whether there is a newer snipux, and saying so."""

from __future__ import annotations

import time
from typing import Callable

from PySide6.QtCore import QTimer

from snipux import __version__, platform, setup_desktop, updates
from snipux.app.tray.menu import TrayMenu
from snipux.app.updating import stages
from snipux.app.updating.status import UpdateStatus

# How long after one check the next is due.
_EVERY_S = 4 * 60 * 60
# By the clock and in short steps, since a timer stands still while the
# computer sleeps.
_TICK_MS = 15 * 60 * 1000


class UpdateChecker:
    """The last answer, and the check in flight."""

    def __init__(self, menu: TrayMenu, status: UpdateStatus):
        self._menu = menu
        self._status = status
        # What the last check found, once it found something newer.
        self.available: updates.Release | None = None
        self._check: updates.UpdateCheck | None = None
        # Whether that one was asked for by nobody.
        self._quiet = False
        self._then: Callable[[], None] | None = None
        self._asked_at = 0.0
        self._timer = QTimer()
        self._timer.setInterval(_TICK_MS)
        self._timer.timeout.connect(self._look_if_due)

    def check(self, opener=None, *, quiet: bool = False) -> None:
        """Ask GitHub whether there is a newer release on the channel
        Settings names, and say so.

        Off the UI thread (`updates.UpdateCheck`), because this is a network
        request and the tray menu must not hang on a proxy that is not
        answering. The reply comes back through a signal, so `on_checked`
        runs here, on the thread that owns the tray.

        `opener` is passed only by tests, which must never reach the
        network.
        """
        if not quiet:
            self._status.show(stages.checking())
        if self._check is not None:
            # One answer is enough, and a second would arrive on top of
            # whatever the user did about the first.
            self._quiet = self._quiet and quiet
            return
        self._quiet = quiet
        self._asked_at = time.time()
        # Held in an attribute, for the same reason every window is -- a
        # QObject with a signal still to deliver is otherwise fair game for
        # the collector, and collecting it mid-emit is a crash rather than a
        # missed message.
        check = updates.UpdateCheck(opener, channel=setup_desktop.load_update_channel())
        check.finished.connect(lambda release: self._on_answer(check, release))
        self._check = check
        check.start()

    def begin(self) -> None:
        """Look now, when this process becomes resident, and every few hours
        while it runs: Snipux starts with the session and may stay for weeks.

        Quiet, so it says nothing unless there is something to say. A
        notification every morning reading "you are up to date" is how a
        useful notice becomes one people learn to dismiss unread.
        """
        # By the launch after an update the installer is done with the file it
        # was run from.
        updates.remove_old_downloads()
        self._timer.start()
        self.look()

    def look(self, opener=None) -> bool:
        """The quiet check. Not where Settings has switched it off, nor while
        an update is under way."""
        if not setup_desktop.load_check_updates() or self._status.is_working:
            return False
        self.check(opener, quiet=True)
        return True

    def _look_if_due(self) -> None:
        if time.time() - self._asked_at >= _EVERY_S:
            self.look()

    def on_channel_changed(self) -> None:
        """What was found is not on offer there. An answer still on its way
        is about the other one."""
        self._check = None
        self.forget()
        self.check(quiet=True)

    def ask_again(self, then: Callable[[], None]) -> None:
        """Check, saying nothing, and do `then` whatever comes back."""
        self._then = then
        self.check(quiet=True)

    def _on_answer(self, check: updates.UpdateCheck, release) -> None:
        if check is not self._check:
            return
        then, self._then = self._then, None
        if then is None:
            self.on_checked(release, quiet=self._quiet)
            return
        self._check = None
        if release is not None and self._is_offered(release):
            self.available = release
        then()

    def on_checked(self, release, *, quiet: bool = False) -> None:
        """Report what the check found, in the terms of the build that is
        actually running: an installed build can download and run the new
        installer, and one that cannot is told where to go instead.
        """
        check, self._check = self._check, None
        if release is None:
            if not quiet:
                why = check.failure if check is not None else ""
                self._status.show(stages.check_failed(why))
            return
        if not self._is_offered(release):
            self._status.answered("")
            self.forget()
            say = self._status.note if quiet else self._status.show
            say(stages.newest())
            return
        self.available = release
        self._status.answered(release.version)
        self._offer(release, asked=not quiet)

    def _is_offered(self, release: updates.Release) -> bool:
        channel = setup_desktop.load_update_channel()
        return updates.should_offer(release.version, __version__, channel)

    def forget(self) -> None:
        """Go back to asking: what was found is installed already."""
        self.available = None
        self._status.forget()
        self._menu.offer_update_check()

    def _offer(self, release: updates.Release, *, asked: bool) -> None:
        asset = platform.current.update_asset_name(release.version)
        if asset and release.asset(asset):
            # Where snipux can finish the job itself, the menu item stops
            # asking a question and offers the answer.
            self._menu.offer_update(release.version)
            self._status.offer(stages.available(release.version), asked=asked)
            return
        how = platform.current.manual_update_hint(release.version)
        self._status.offer(stages.available_by_hand(release.version, how), asked=asked)
