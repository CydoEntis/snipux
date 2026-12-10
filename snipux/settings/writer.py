"""Instant apply: a setting is written the moment it is changed.

One key at a time, never a page's worth: the chooser, the overlay and the
editor write some of the same keys while Settings is open, and writing back
what a control showed an hour ago would undo them.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from .. import setup_desktop
from ..i18n import tr

# Long enough that typing a word is one write, short enough that nobody can
# change a setting and quit ahead of it.
DEBOUNCE_MS = 300


class Writer(QObject):
    """`saved` carries the name of what was written, `failed` a sentence to
    show. A name is the config key, as in `setup_desktop.save_<name>`."""

    saved = Signal(str)
    failed = Signal(str)

    def __init__(self, config_dir: Path | None = None, parent: QObject | None = None):
        super().__init__(parent)
        self.config_dir = config_dir
        self._waiting: dict[str, tuple[Callable[[], bool], str]] = {}
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(DEBOUNCE_MS)
        self._timer.timeout.connect(self.flush)

    def save(self, name: str, value) -> bool:
        """Write `value` through `setup_desktop.save_<name>`, now."""
        return self.apply(name, self._saver(name, value))

    def save_later(self, name: str, value) -> None:
        """`save`, once nothing more has been typed for `DEBOUNCE_MS`."""
        self.later(name, self._saver(name, value))

    def apply(self, name: str, write: Callable[[], bool], problem: str = "") -> bool:
        """Do a write of another shape, now. `write` returns False when it
        could not; `problem` replaces the usual sentence about that."""
        # An older value still waiting must not land on top of this one.
        self._waiting.pop(name, None)
        if write():
            self.saved.emit(name)
            return True
        self.failed.emit(problem or self._cannot_write())
        return False

    def later(self, name: str, write: Callable[[], bool], problem: str = "") -> None:
        self._waiting[name] = (write, problem)
        self._timer.start()

    def flush(self) -> None:
        """Write everything still waiting."""
        self._timer.stop()
        while self._waiting:
            name = next(iter(self._waiting))
            self.apply(name, *self._waiting[name])

    def _saver(self, name: str, value) -> Callable[[], bool]:
        save = getattr(setup_desktop, f"save_{name}")
        return lambda: save(value, self.config_dir)

    def _cannot_write(self) -> str:
        return tr("Could not save. Check your settings folder is writable.")
