"""How a launch finds the snipux already running and passes it a request.

The shape only; `local_socket.py` is the real one, and tests have their own.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from enum import Enum
from pathlib import Path
from typing import Callable


class Delivery(Enum):
    """What became of a request that expects the resident's ack."""

    ACKNOWLEDGED = "acknowledged"
    # Read and hung up on, with no ack: a resident from before the editors.
    IGNORED = "ignored"
    # Connected, never answered: a resident whose event loop is busy. It has
    # the request, and will act on it.
    NO_ANSWER = "no answer"
    # Not even connected: the resident went away after try_claim() saw it.
    UNREACHABLE = "unreachable"


class SnipReply(ABC):
    """Where the snip an AI tool asked the user for is answered: the line the
    ask came on (`snipux mcp`'s ask_user_to_snip). One answer, then it is
    done; a later one goes nowhere. Sentences are for the AI tool, so English."""

    @abstractmethod
    def taken(self, path: Path) -> None:
        """The user took a snip, and it is at `path`."""

    @abstractmethod
    def cancelled(self) -> None:
        """The user closed the overlay without taking one."""

    @abstractmethod
    def failed(self, reason: str) -> None:
        """No snip could be taken, and `reason` is why."""


class Transport(ABC):
    """Single-instance coordination and minimal cross-process signaling.

    Same DI shape the codebase already uses for `BackendRegistry` (main's
    `registry` param) and `GeometryProvider` (overlay) — a real
    implementation for production, a fake one for tests, both satisfying
    this shape and injected rather than constructed internally.
    """

    @abstractmethod
    def try_claim(self) -> bool:
        """Attempt to become the primary (resident) instance.

        Returns True if this call is now the primary instance, False if
        another instance already holds that role. Raises `ClaimError` when
        neither is true: nothing answers, and this call cannot listen.
        """

    @abstractmethod
    def send_snip_request(self) -> None:
        """Ask the primary instance to run a capture. Called by a
        non-primary launch, after its own `try_claim()` returned False.
        """

    @abstractmethod
    def send_record_request(self) -> None:
        """Ask the primary instance to open the overlay on its record side
        -- `send_snip_request` for the record shortcut.
        """

    @abstractmethod
    def send_settings_request(self) -> None:
        """Ask the primary instance to raise its Settings window (SNX-78).
        Same shape as `send_snip_request`, and for the same reason: a
        `--settings` launch that found an instance already resident hands
        the request to it rather than opening a second, disconnected
        window that could never rebind that instance's own live hotkey
        registration.
        """

    @abstractmethod
    def send_open_request(self, path: Path) -> Delivery:
        """Ask the primary instance to open `path` in its editor. Same
        shape as `send_snip_request`/`send_settings_request`, for the same
        reason: `path` is opened by whichever instance is actually resident,
        not by this short-lived one.
        """

    @abstractmethod
    def send_editor_request(self, editor: str) -> Delivery:
        """Ask the primary instance to open an empty editor, "image" or
        "video" -- `snipux --editor`, or one of the two flags it replaced,
        with no file.
        """

    @abstractmethod
    def send_history_request(self) -> Delivery:
        """Ask the primary instance to show its history -- `--history`."""

    @abstractmethod
    def send_tool_request(self, tool: str) -> Delivery:
        """Ask the primary instance for `tool`, one of `handoff.TOOL_REQUESTS`."""

    @abstractmethod
    def send_quit_request(self) -> Delivery:
        """Ask the primary instance to quit -- `--quit`, and the only way to
        on a desktop with no tray icon. `Delivery.UNREACHABLE` when there is
        none, which is why this is not preceded by a `try_claim()`.
        """

    @abstractmethod
    def ask_version(self) -> str | Delivery:
        """The running snipux's version, as it says it. Otherwise
        `Delivery.IGNORED` for one too old to be asked, which hangs up on the
        question, `NO_ANSWER` for one too busy to say, and `UNREACHABLE` for
        one already gone.
        """

    @abstractmethod
    def listen(
        self,
        on_snip_request: Callable[[], None],
        on_settings_request: Callable[[], None],
        on_open_request: Callable[[Path], None],
        on_editor_request: Callable[[str], None],
        on_history_request: Callable[[], None] | None = None,
        on_quit_request: Callable[[], None] | None = None,
        on_record_request: Callable[[], None] | None = None,
        on_tool_request: Callable[[str], None] | None = None,
        on_copy_request: Callable[[Path], None] | None = None,
        on_ask_request: Callable[[str, SnipReply], None] | None = None,
    ) -> None:
        """Primary-instance only: call `on_snip_request` for every snip
        request, `on_settings_request` for every Settings request,
        `on_open_request` for every path, `on_history_request`,
        `on_quit_request` and `on_record_request` for those,
        `on_tool_request` for a tool, by its name, and
        `on_editor_request` for every editor ("image" or "video"), that a
        later, non-primary launch forwards. `snipux mcp` sends the last two:
        `on_copy_request` a path to copy, and `on_ask_request` the words
        it asks the user for a snip with, and where to answer. A request
        with no callback is dropped like any byte this does not know.
        """


    def release(self) -> None:
        """Primary-instance only: stop being it, so the next launch finds
        nobody answering and becomes the resident itself. What an update
        does just before starting the new version, which would otherwise
        hand this process a request and exit.

        Not abstract: a transport with nothing to let go of does nothing.
        `try_claim()` takes the role back.
        """


class ClaimError(RuntimeError):
    """No snipux answered, and this launch could not listen either, so
    nothing would ever hear a request. The message is for the user."""
