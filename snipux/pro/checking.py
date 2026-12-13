"""Asking Lemon Squeezy off the UI thread, and telling the views that the
key changed."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QCoreApplication, QObject, Signal

from ..worker import start_thread
from . import licence
from .lemonsqueezy import Answer


class LicenceCall(QObject):
    """One request, reporting its `Answer` through `finished`."""

    finished = Signal(object)

    def __init__(self, ask: Callable[[], Answer]):
        super().__init__()
        self._ask = ask

    def start(self) -> None:
        # Daemon: quitting must not wait on a request a dead network holds.
        start_thread(self, self._run, "snipux-licence")

    def _run(self) -> None:
        self.finished.emit(self._ask())


class Changes(QObject):
    """`changed` after every write of the key: badges and the Pro page
    follow it."""

    changed = Signal()

    def tell(self) -> None:
        try:
            self.changed.emit()
        except RuntimeError:
            # The application, and this with it, has gone.
            pass


_changes: Changes | None = None


def changes() -> Changes:
    global _changes
    if _changes is None:
        _changes = Changes(QCoreApplication.instance())
        licence.listen(_changes.tell)
    return _changes
