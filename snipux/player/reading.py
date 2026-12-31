"""Asking ffmpeg things about a recording without the window waiting.

Starting a program holds up the thread that does it, on Windows for up to a
tenth of a second, and what comes back takes work as well.
"""

from __future__ import annotations

import subprocess
import threading
from typing import Callable

from PySide6.QtCore import QObject, Signal

from .. import platform
from ..worker import start_thread

# Only Windows has it, and would open a console otherwise.
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class Reading(QObject):
    """Each of `commands` in turn, and what `made_of` makes of all that they
    wrote. A program that is not there wrote nothing."""

    done = Signal(object)

    def __init__(self, commands: list[list[str]], made_of: Callable[[list[bytes]], object]):
        super().__init__()
        self._commands = commands
        self._made_of = made_of
        self._lock = threading.Lock()
        self._process: subprocess.Popen | None = None
        self._dropped = False

    def start(self) -> None:
        start_thread(self, self._run, "snipux-reading")

    def _run(self) -> None:
        wrote = [self._answer(command) for command in self._commands]
        if not self._dropped:
            self.done.emit(self._made_of(wrote))

    def _answer(self, command: list[str]) -> bytes:
        with self._lock:
            if self._dropped:
                return b""
            try:
                self._process = process = subprocess.Popen(
                    command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL, creationflags=_NO_WINDOW,
                )
            except OSError:
                return b""
        platform.current.give_way(process.pid)
        return process.communicate()[0]

    def drop(self) -> None:
        """Nobody waits for it any more. It may be over, and gone."""
        with self._lock:
            self._dropped = True
            if self._process is not None:
                self._process.kill()
