"""Asking whether there is a newer snipux, and saying so."""

from __future__ import annotations

import datetime

from snipux import __version__, platform, setup_desktop, updates
from snipux.app.tray.menu import TrayMenu
from snipux.app.updating import stages
from snipux.app.updating.status import UpdateStatus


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
        # Held in an attribute, for the same reason every window is -- a
        # QObject with a signal still to deliver is otherwise fair game for
        # the collector, and collecting it mid-emit is a crash rather than a
        # missed message.
        check = updates.UpdateCheck(opener, channel=setup_desktop.load_update_channel())
        check.finished.connect(lambda release: self.on_checked(release, quiet=self._quiet))
        self._check = check
        check.start()

    def check_daily(self, opener=None) -> bool:
        """The once-a-day check, run when this process becomes resident.

        A stored date rather than a timer: snipux is open while it is being
        used and closed the rest of the time, so a timer set to fire every
        twenty-four hours would go off mid-session or never. The first
        launch after the day turns over is the moment that actually exists.

        Not at all where Settings has switched it off.

        Quiet, so it says nothing unless there is something to say. A
        notification every morning reading "you are up to date" is how a
        useful notice becomes one people learn to dismiss unread.
        """
        today = datetime.date.today().isoformat()
        if setup_desktop.load_update_checked_on() == today:
            return False
        # Here because it is once a day at most, and by the launch after an
        # update the installer is done with the file it was run from.
        updates.remove_old_downloads()
        if not setup_desktop.load_check_updates():
            return False
        # The date is written when an answer comes back (`on_checked`), not
        # here: stamped before asking, a launch with no network used up the
        # day's check without making it.
        self.check(opener, quiet=True)
        return True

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
        setup_desktop.save_update_checked_on(datetime.date.today().isoformat())
        channel = setup_desktop.load_update_channel()
        if not updates.should_offer(release.version, __version__, channel):
            if not quiet:
                self._status.show(stages.newest())
            return
        self.available = release
        self._offer(release)

    def forget(self) -> None:
        """Go back to asking: what was found is installed already."""
        self.available = None
        self._menu.offer_update_check()

    def _offer(self, release: updates.Release) -> None:
        asset = platform.current.update_asset_name(release.version)
        if asset and release.asset(asset):
            # Where snipux can finish the job itself, the menu item stops
            # asking a question and offers the answer.
            self._menu.offer_update(release.version)
            self._status.show(stages.available(release.version))
            return
        how = platform.current.manual_update_hint(release.version)
        self._status.show(stages.available_by_hand(release.version, how))
