"""What an OS does about where Snipux runs from, and replacing it."""

from __future__ import annotations

import sys
from pathlib import Path

from snipux.i18n import tr

from .. import package


class InstallOperations:
    """The launch that installs, relaunches or updates itself. Every one has
    a portable default that does nothing."""

    def ensure_stable_install(self) -> Path | None:
        """SNX-103: relocate this running process to a stable, durable
        location before anything else points at it, if that is even a
        thing this platform's distribution needs. Not one of the six
        required operations above -- most platforms have no answer to
        give: a `pip`/`pipx` install or a source checkout already runs
        from a location a package manager, not this app, is responsible
        for keeping stable, so the default here is a plain no-op every
        platform inherits unless it overrides this.

        `WindowsPlatform` is the one override today: a portable, single-
        file `snipux.exe` -- the route for everyone the installer cannot
        serve, since Smart App Control blocks an unsigned one outright --
        has no package manager behind it at all, so it has to make that
        guarantee about itself. Run *from* the installer it is a no-op,
        because that installs to the very path this would copy to. `app._become_resident()`
        calls this once, on every launch
        that becomes the resident instance, before it does anything that
        might point a shortcut at this process's own, possibly-about-to-
        be-deleted launch location.

        Returns the stable path this process relocated itself to, or
        `None` when there was nothing to relocate -- either this base
        no-op, or a real override that had nothing to do (already running
        from that stable location, or not a build that needs one at all).
        Never raises: a platform that can't relocate itself reports why
        through whatever channel its own override already uses for a note
        (see e.g. `WindowsPlatform.install_desktop_integration`'s), the
        same "a step that can't run is reported, not crashed on" rule as
        every other operation on this interface.
        """
        return None

    def hand_off_to_stable_install(self, arguments: list[str]) -> int | None:
        """Finish this launch from the stable install instead of from this
        process, where a build has one that starts faster than it does.
        The exit code to end with, or `None` to carry on here -- the answer
        everywhere but a portable Windows exe. Never raises.
        """
        return None

    def relaunch_without_console(self) -> bool:
        """#52: start the resident app again in a process that no console
        can take down, and return True so the caller can simply exit.

        `app.cli()` asks this before a bare `snipux` becomes the tray app.
        Only Windows answers True (see `WindowsPlatform`'s override): a
        console-stub launcher there runs snipux inside a console, and
        closing that console ends everything attached to it. Nothing on
        Linux or macOS ties a process's life to the terminal that started it
        in a way this could fix, so the default is False -- "run in place",
        which is what every launch did before this existed.

        Never raises. False is also the answer when a platform that would
        relaunch cannot, so the caller always has a working fallback.
        """
        return False

    def certificate_bundle(self) -> Path | None:
        """The system's list of certificate authorities, or None where
        Python finds that by itself."""
        return None

    def fetch_authorities(self, url: str, user_agent: str) -> bool:
        """Have the system fetch the certificate authorities it needs for
        `url`, which Python has just refused. Whether asking again may work.
        """
        return False

    def update_asset_name(self, version: str) -> str | None:
        """Which file on the release this build updates itself from, or
        None when it cannot -- which is the default.

        None is not a failure: a `.deb` needs root, so the honest answer
        for it is that the release page is where the user goes. A platform that returns a name is promising
        `install_update` knows what to do with that file.
        """
        return None

    def build_kind(self) -> str:
        """How this copy was installed, in the one word the daily count
        sends (`snipux.usage`): `installer`, `portable`, `appimage`, `deb`,
        `pip` or `other`. The default knows only the copies Python runs.
        """
        if not getattr(sys, "frozen", False) and package.is_pip_install():
            return "pip"
        return "other"

    def install_update(self, downloaded: "Path") -> bool:
        """Apply the file `update_asset_name` named, and say whether it is
        going ahead. Called only after the user has clicked Update.

        True means the application is about to be replaced and should stop:
        every route here ends with this process exiting so its own file can
        be written, and with the new one started in its place. False means
        nothing happened and snipux carries on as it was.

        Raises `UpdateError` instead of returning False when it knows what
        went wrong and what the user should do about it -- a full disk, a
        folder it cannot write to. Its message is shown as it is.
        """
        return False

    def relaunch_after_update(self) -> bool | None:
        """Start the snipux `install_update` just put in place, and say
        whether it started. Called after `install_update` returned True and
        after this process has stopped listening for requests, so the new
        one finds nobody answering and becomes the resident itself.

        None -- the default -- means this is not the application's job
        here: whatever is doing the update (Windows' installer, the portable
        exe's new version) waits for this process to end, or ends it, and
        brings the new one up on its own. False means the new version is
        installed and could not be started, so this process stays and tells
        the user to restart it. `UpdateError` means it was not installed
        after all, and this process stays.
        """
        return None

    def update_kept_waiting(self, version: str) -> str:
        """What to say when a window of Snipux's would not close, so it
        cannot restart into the update."""
        return tr(
            "Snipux {version} is installed. Quit Snipux and open it again to use it.",
            version=version,
        )

    def confirm_update(self) -> bool:
        """Whether this is the first time the version an update installed
        has come up. Whatever was kept in case it did not is dropped.
        """
        return False

    def manual_update_hint(self, version: str) -> str:
        """One sentence telling the user how to install `version` over this
        build by hand -- what the tray says when `update_asset_name` has no
        answer. The command differs for every way of installing snipux, so
        a platform with more than one names the right one.
        """
        if getattr(sys, "frozen", False):
            return tr("Download it from the Releases page.")
        return package.manual_update_hint()
