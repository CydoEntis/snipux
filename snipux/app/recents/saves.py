"""The snips and recordings snipux saved lately."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QFile, QObject, QUrl, Signal
from PySide6.QtGui import QDesktopServices

from snipux import output, setup_desktop
from snipux.app.notices import Notices
from snipux.config.pins import pinned_paths
from snipux.i18n import tr


def gone(path: Path) -> str:
    """What to say of a file that was there when it was listed."""
    return tr("{name} is gone -- it was moved, renamed or deleted.", name=path.name)


class RecentSaves(QObject):
    """The stored list, and opening something on it."""

    changed = Signal()

    def __init__(self, notices: Notices):
        super().__init__()
        self._notices = notices
        # The window the recording being made is of.
        self.recording_window = ""

    def add(self, *paths: Path) -> None:
        for path in paths:
            setup_desktop.add_recent_capture(path)
        self.changed.emit()

    def describe(self, path: Path, *, window: str = "", duration: str = "") -> None:
        """Note what the file itself does not say. One that was only copied is
        noted in memory, as it is nowhere else."""
        copy = next(
            (item for item in output.copy_history()
             if item.kind == "file" and item.value == path),
            None,
        )
        if copy is not None:
            output.describe_copy(copy, window=window, duration=duration)
        listed = path in setup_desktop.load_recent_captures() or path in pinned_paths()
        if listed and (window or duration):
            setup_desktop.save_capture_detail(path, window=window, duration=duration)
        self.changed.emit()

    def existing(self) -> list[Path]:
        return [path for path in setup_desktop.load_recent_captures() if path.exists()]

    def prune(self) -> list[Path]:
        """What is still on disk, with the rest dropped from the list for
        good, so a file that vanished once does not keep costing every later
        look. The config file is only rewritten when something was dropped."""
        stored = setup_desktop.load_recent_captures()
        survivors = [path for path in stored if path.exists()]
        if survivors != stored:
            setup_desktop.save_recent_captures(survivors)
        return survivors

    def open(self, path: Path) -> None:
        """Open a saved file in the system's default app for it -- never
        snipux's own review window or player, which are for something just
        captured, not something being revisited later.

        A file can vanish between the list being built and an actual click.
        Caught here rather than left to `QDesktopServices.openUrl` to fail
        silently: the entry is dropped and a toast says why nothing opened.
        """
        if not path.exists():
            self._drop(path)
            self._notices.say(gone(path))
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def throw_away(self, path: Path) -> bool:
        """Into the desktop's own trash, where it can be had back from. Never
        deleted outright instead, where there is no trash to put it in.
        Whether it is gone."""
        if path.exists() and not QFile.moveToTrash(str(path))[0]:
            self._notices.warn(tr("Could not move {name} to the trash.", name=path.name))
            return False
        self._drop(path)
        return True

    def _drop(self, path: Path) -> None:
        survivors = [p for p in setup_desktop.load_recent_captures() if p != path]
        setup_desktop.save_recent_captures(survivors)
        self.changed.emit()
