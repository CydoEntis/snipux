"""The Snipux the user runs, for what only it can do here: hold a copy on the
clipboard after this process has gone, and put the snipping overlay in front
of the user. When none is running, one is started for the purpose -- as
open_in_editor starts one -- and stays running as the user's own.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from ..toolbox import ToolError
from .machine import wait_with_events
from .notes import tell
from .opening import launcher, start_detached

# A Snipux started cold takes a second or two to listen; a slow disk, more.
STARTING_SECONDS = 20
_POLL_SECONDS = 0.25

OLDER_SNIPUX = (
    "The Snipux that is running is older than this one and cannot do that. Ask "
    "the user to update Snipux, or to quit it from the tray and start it again."
)


def _transport():
    from snipux.app.local_socket import QLocalSocketTransport

    return QLocalSocketTransport()


class Resident:
    """Each step can be swapped, so tests neither reach a running Snipux nor
    start one. `transport` makes what `app.local_socket.QLocalSocketTransport`
    is: something with `send_copy_request`, `send_ask_request` and
    `is_answering`."""

    def __init__(
        self,
        transport: Callable[[], object] = _transport,
        find_launcher: Callable[[], tuple[list[str], Path]] = launcher,
        start: Callable[[list[str], Path], bool] = start_detached,
        wait: Callable[[float], None] = wait_with_events,
    ):
        self._transport = transport
        self._find_launcher = find_launcher
        self._start = start
        self._wait = wait

    def copy(self, path: Path):
        """A `Delivery`: how the request to copy `path` went."""
        from snipux.app.transport import Delivery

        delivery = self._transport().send_copy_request(path)
        if delivery is not Delivery.UNREACHABLE:
            return delivery
        self._start_snipux()
        return self._transport().send_copy_request(path)

    def ask(self, prompt: str, seconds: float):
        """An `app.ask_line.Asked`: what came of asking the user for a snip."""
        from snipux.app.ask_line import UNREACHABLE

        asked = self._transport().send_ask_request(prompt, seconds)
        if asked.outcome != UNREACHABLE:
            return asked
        self._start_snipux()
        return self._transport().send_ask_request(prompt, seconds)

    def _start_snipux(self) -> None:
        command, folder = self._find_launcher()
        if not self._start(command, folder):
            raise ToolError(
                f"Snipux is not running, and it could not be started with {command[0]}. "
                "Ask the user to start Snipux, then try again."
            )
        tell("started Snipux, which was not running")
        for _ in range(round(STARTING_SECONDS / _POLL_SECONDS)):
            self._wait(_POLL_SECONDS)
            if self._transport().is_answering():
                return
        raise ToolError(
            f"Snipux was started, but did not answer within {STARTING_SECONDS} seconds. "
            "Ask the user whether it is running (it has an icon in the tray), then try again."
        )
