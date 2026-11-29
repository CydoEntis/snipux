"""Handing over to the version that was just installed."""

from __future__ import annotations

from typing import Callable

from PyQt6.QtWidgets import QWidget

from snipux import log, platform
from snipux.app.notices import Notices
from snipux.app.transport import ClaimError, Transport
from snipux.app.updating.check import UpdateChecker


class UpdateRestart:
    """`windows` are the ones that may refuse to close, `listen` starts
    answering requests again, and `quit` ends this process."""

    def __init__(
        self,
        checker: UpdateChecker,
        notices: Notices,
        transport: Transport,
        *,
        windows: Callable[[], list[QWidget]],
        listen: Callable[[], None],
        quit: Callable[[], None],
    ):
        self._checker = checker
        self._notices = notices
        self._transport = transport
        self._windows = windows
        self._listen = listen
        self._quit = quit

    def restart(self) -> None:
        """Stops listening *first*. A snipux started while this one still
        answers would do what every second launch does -- pass its request
        to the resident and exit -- and this one quits a moment later, so
        the update would end with nothing running at all. With the socket
        released the new one finds nobody home and becomes the resident,
        and there is never a moment with two.
        """
        release = self._checker.available
        version = release.version if release is not None else ""
        # Asked before anything is let go of: a window that refuses to close
        # cancels the quit below, and by then this process would be one
        # nothing can reach, beside the one just started.
        for window in self._windows():
            if window.isVisible() and not window.close():
                self._notices.say(platform.current.update_kept_waiting(version))
                return
        self._transport.release()
        try:
            relaunched = platform.current.relaunch_after_update()
        except platform.UpdateError as exc:
            # Nothing was installed, so the update is still there to pick.
            self._listen_again()
            self._notices.say(str(exc))
            return
        if relaunched is None:
            # Not ours to restart: what is now doing the update starts the
            # new one itself.
            self._notices.say("Updating Snipux…")
            self._quit()
        elif relaunched:
            self._notices.say(f"Updated to Snipux {version}, restarting…")
            self._quit()
        else:
            self._stay(version)

    def _stay(self, version: str) -> None:
        """Installed, and still running the old version."""
        self._listen_again()
        self._checker.forget()
        self._notices.say(
            f"Snipux {version} is installed but could not start on its "
            "own. Quit Snipux from the tray and open it again to use it."
        )

    def _listen_again(self) -> None:
        """Otherwise the shortcut would start a second snipux beside this
        one."""
        try:
            if self._transport.try_claim():
                self._listen()
        except ClaimError as exc:
            log.note(f"Note: {exc}")
